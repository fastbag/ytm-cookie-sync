// Offline tests: when and how the panel shows the sign-in window. Actual panel script, synthetic DOM.
// What it looks like in real browsers is checked by tests/mobile/check.py.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const { test } = require('node:test');
const html = fs.readFileSync(path.join(__dirname, '../ytm_cookie_sync/rootfs/app/index.html'), 'utf8');
const source = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const settle = async () => { for (let i = 0; i < 80; i++) await Promise.resolve(); };

// picture: what the sign-in window shows, as one number per picture point
function panel({width, height, login = false, keyboard = 0, viewOk = true, picture}) {
  const elements = new Map(), posts = [], timers = [], listeners = {};
  const data = {status:{status:'x', message:'', dry_run:true, login_active:login, language:'de', op:{seq:1, action:null, state:'idle', message:''}}};
  const element = id => {
    if (!elements.has(id)) elements.set(id, {style:{}, dataset:{}, textContent:'', innerHTML:'', value:'', className:''});
    return elements.get(id);
  };
  const window = {innerWidth:width, innerHeight:height, addEventListener:(n, f) => { listeners[n] = f; }};
  window.top = window;
  window.visualViewport = {scale:1, offsetTop:0, get height(){ return window.innerHeight - keyboard; }, addEventListener:() => {}};
  const stage = element('stage'), vnc = element('vnc');
  Object.defineProperty(stage, 'clientWidth', {get:() => window.innerWidth});
  Object.defineProperty(stage, 'clientHeight', {get:() => parseFloat(element('viewer').style.height) - 64});
  Object.defineProperty(vnc, 'clientWidth', {get:() => window.innerWidth});
  Object.defineProperty(vnc, 'clientHeight', {get:() => vnc.style.height ? parseFloat(vnc.style.height) : window.innerHeight - 56});
  const context = vm.createContext({window, navigator:{language:'de', maxTouchPoints:5}, location:{pathname:'/x/'}, confirm:() => true,
    document:{getElementById:element, addEventListener:() => {}, hidden:false, createElement:() => ({getContext:() => ({drawImage:() => {},
      getImageData:() => ({data:Array.from({length:24 * 24 * 4}, (_, i) => picture(Math.floor(i / 4)))})})})}, setInterval:() => 0,
    setTimeout:f => timers.push(f), clearTimeout:id => { timers[id - 1] = null; },
    fetch:async (url, o = {}) => {
      if (o.method === 'POST') {
        posts.push([url.split('/').pop(), o.body && JSON.parse(o.body)]);
        if (url.endsWith('api/login')) data.status.login_active = true;
        return {ok:true, json:async () => ({ok:url.endsWith('api/view') ? viewOk : true})};
      }
      return {ok:true, json:async () => structuredClone(url.endsWith('api/setup') ? {complete:true} : data.status)};
    }});
  vm.runInContext(source, context);
  if (picture) vnc.contentDocument = {querySelector:() => ({width:390, height:640}), documentElement:{classList:{contains:() => true}}};
  const p = {element, posts, data, window, listeners, run:cmd => vm.runInContext(cmd, context),
    async tick(){ await settle(); for (const f of timers.splice(0)) if (f && !/timeout/.test(f)) f(); await settle(); },
    async load(){ await settle(); await p.run('load()'); await p.tick(); },
    set keyboard(v){ keyboard = v; }, sizes:() => posts.filter(x => x[0] === 'view').map(x => [x[1].width, x[1].height])};
  return p;
}

test('phone: starting the sign-in opens the full view in the size of the phone', async () => {
  for (const [w, h] of [[320, 512], [375, 611], [390, 704], [430, 804]]) {
    const p = panel({width:w, height:h});
    await p.load();
    assert.equal(p.element('viewer').style.display, undefined);
    await p.run("act('login')");
    await p.tick();
    assert.equal(p.element('viewer').className, 'full');
    assert.match(p.element('vnc').src, /vnc\.html\?autoconnect=1&resize=scale&/);
    assert.deepEqual(p.sizes().at(-1), [w, h - 64]);
  }
});
test('phone: a sign-in started elsewhere is offered, not taken over', async () => {
  const p = panel({width:390, height:704, login:true});
  await p.load();
  assert.notEqual(p.element('viewer').className, 'full');
  assert.equal(p.element('reopen').style.display, 'block');
  assert.deepEqual(p.posts, []);
  p.run("setView('full')");
  await p.tick();
  assert.deepEqual(p.sizes(), [[390, 640]]);
  p.run('setView(null)');                                  // Back
  await p.load();
  assert.equal(p.element('viewer').style.display, 'none');
  assert.equal(p.element('vnc').src, 'about:blank');
  assert.equal(p.element('reopen').style.display, 'block');
  assert.equal(p.data.status.login_active, true);
  assert.deepEqual(p.posts.map(x => x[0]), ['view']);      // going back neither ends nor checks the sign-in
});
test('phone: the keyboard moves the picture but does not resize the window', async () => {
  const p = panel({width:390, height:704, login:true});
  await p.load();
  p.run("setView('full')");
  await p.tick();
  p.run('tapY = 500');
  p.keyboard = 336;
  p.run('layout()');
  await p.tick();
  assert.equal(p.element('viewer').style.height, '368px');
  assert.equal(p.element('vnc').style.height, '640px');
  assert.equal(parseFloat(p.element('vnc').style.top), -(640 - 304));
  assert.deepEqual(p.sizes(), [[390, 640]]);
  p.keyboard = 0;
  p.run('layout()');
  await p.tick();
  assert.equal(parseFloat(p.element('vnc').style.top), 0);
  assert.deepEqual(p.sizes(), [[390, 640]]);
});
test('phone: turning and zooming ask for a new size, never above the largest', async () => {
  const p = panel({width:390, height:704, login:true});
  await p.load();
  p.run("setView('full')");
  await p.tick();
  p.run('zoomBy(1)');
  await p.tick();
  assert.deepEqual(p.sizes().at(-1), [312, 512]);
  for (let i = 0; i < 9; i++) p.run('zoomBy(-1)');
  await p.tick();
  assert.deepEqual(p.sizes().at(-1), [780, 900]);
  p.run('zoom = 3');
  Object.assign(p.window, {innerWidth:844, innerHeight:334});
  p.listeners.resize?.();
  p.run('layout()');
  await p.tick();
  const [w, h] = p.sizes().at(-1);
  assert.equal(h, 400);
  assert.ok(Math.abs(w / h - 844 / 270) < 0.01 && w <= 1280);
});
test('computer: the window stays below the panel in its largest size, a narrow one is fitted', async () => {
  for (const [w, mode, size] of [[1440, 'remote', [1280, 900]], [1280, 'remote', [1280, 900]], [1024, 'scale', [1024, 712]]]) {
    const p = panel({width:w, height:768, login:true});
    await p.load();
    assert.equal(p.element('viewer').className, '');
    assert.equal(p.element('viewer').style.display, 'block');
    assert.equal(p.element('reopen').style.display, 'none');
    assert.ok(p.element('vnc').src.includes(`&resize=${mode}&`));
    assert.deepEqual(p.sizes().at(-1), size);
  }
});
test('a refused size is asked for again, an accepted one is not', async () => {
  for (const viewOk of [true, false]) {
    const p = panel({width:1440, height:900, login:true, viewOk});
    for (let i = 0; i < 3; i++) await p.load();
    assert.equal(p.sizes().length > 1, !viewOk);
  }
});
test('taps are held back until the page is drawn and still, and never for good', async () => {
  const page = i => i % 7 * 30;
  let n = 0;
  for (const [name, picture, ready, unsure] of [
    ['drawn and still', page, 7, false], ['blank', () => 255, 60, true], ['no connection yet', undefined, 60, true],
    ['always moving', i => page(i) + (n % 2) * 40, 60, true], ['only a text cursor blinks', i => i === 5 ? (n % 2) * 255 : page(i), 7, false],
    ['drawn late', i => n < 20 ? 255 : page(i), 27, false]]) {
    n = 0;
    for (const width of [390, 1440]) {
      const p = panel({width, height:900, login:true, picture});
      await p.load();
      if (width === 390) p.run("setView('full')");
      assert.equal(p.element('wait').style.display, 'flex');
      let steps = 0;
      for (n = 0; p.element('wait').style.display !== 'none' && steps < 100; steps++) { n = steps; await p.tick(); }
      assert.ok(Math.abs(steps - ready) <= 2, `${name}: ${steps} steps`);
      assert.equal(p.run('unsure'), unsure, name);
      assert.equal(p.run('openText() === L.v_slow'), unsure, name);
      p.run('setView(null)');
      assert.equal(p.element('wait').style.display, 'none');
    }
  }
});
test('the window closes when the sign-in ends', async () => {
  const p = panel({width:390, height:704});
  await p.load();
  await p.run("act('login')");
  await p.tick();
  p.data.status.login_active = false;
  await p.load();
  assert.equal(p.element('viewer').style.display, 'none');
  assert.equal(p.element('reopen').style.display, 'none');
});
