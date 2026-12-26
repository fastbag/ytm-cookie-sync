// Run from the repository root with playwright-core and an installed Chromium.
// No server, extensions, desktop session, real clipboard, credentials, or remote login.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {execFileSync} = require('node:child_process');
const {chromium, webkit} = require('playwright-core');
const root = 'http://127.0.0.1:18158/ingress/';
const base = '4fbeba7d49c0c7955bc973117200925ff8765704';
const source = 'ytm_cookie_sync/rootfs/app/index.html';
const original = execFileSync('git', ['show', base + ':' + source], {encoding:'utf8'});
const current = fs.readFileSync(source, 'utf8');
const read = file => fs.readFileSync('ytm_cookie_sync/' + file, 'utf8');
assert.match(read('config.yaml'), /^ingress_entry: "index\.html\?v=0\.4\.7"$/m);
const screen = '<!doctype html><html class="noVNC_connected"><body style="margin:0">'+
  '<div id="noVNC_container"><canvas width="360" height="540" style="width:100%"></canvas></div>'+
  '<script>const box=document.querySelector("canvas");const g=box.getContext("2d");'+
  'g.fillStyle="white";g.fillRect(0,0,360,540);g.fillStyle="navy";g.fillRect(15,210,310,64);'+
  'g.fillStyle="white";g.font="16px sans-serif";g.fillText("Test: input unavailable",30,244);'+
  'box.addEventListener("paste",e=>e.preventDefault());</script></body></html>';

async function exercise(browser, width, height, language, touch) {
  const ctx = await browser.newContext({locale:language, viewport:{width,height}, hasTouch:touch,
    // WebKit's offline emulation fails before Playwright can fulfill even a local page.
    // Every request is fulfilled in memory below or aborted, with no route.continue().
    isMobile:touch, offline:browser.browserType().name() === 'chromium',
    serviceWorkers:'block', acceptDownloads:false});
  const page = await ctx.newPage();
  const posts = [], errors = [], unknown = [];
  let active = false, verified = false, failed = false, seq = 0, version;
  page.setDefaultTimeout(6000);
  page.on('pageerror', e => errors.push(e.name));
  page.on('dialog', async d => { errors.push('unexpected prompt'); await d.dismiss(); });
  await ctx.routeWebSocket('**/*', ws => { unknown.push('websocket'); ws.close(); });
  await ctx.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url());
    if (!req.url().startsWith(root)) { unknown.push('outside fixture'); return route.abort(); }
    const path = url.pathname.substring('/ingress/'.length);
    const send = body => route.fulfill({contentType:'text/html; charset=UTF-8', body});
    if (path === 'index.html') return send(version === '0.4.6' ? original : current);
    if (path === 'vnc.html' && active) return send(screen);
    if (req.method() === 'POST') {
      if (path === 'api/view') return route.fulfill({json:{ok:true}});
      posts.push(path);
      if (path === 'api/setup/login') { active = true; failed = verified = false; }
      else if (path === 'api/login_done') { active = false; failed = true; }
      else { unknown.push(path); return route.abort(); }
      ++seq;
      return route.fulfill({json:failed ? {ok:false, message:'not_signed_in'} : {ok:true}});
    }
    const steps = {ma:'ok', po:'ok', token:'ok', email:'ok', signin:verified?'ok':'missing', active:'missing'};
    if (path === 'api/setup') return route.fulfill({json:{complete:false, login_active:active,
      csrf:'synthetic', steps, job:{}, ma_slug:'synthetic', ma_target:'local', env_error:''}});
    if (path === 'api/status') return route.fulfill({json:{status:active?'login_mode':'dry_run',
      message:'Test', dry_run:true, login_active:active, language, addon_version:version,
      op:{seq,state:failed?'error':'done',action:failed?'login_done':active?'login':null,
          message:failed?'not_signed_in':''}}});
    unknown.push(path);
    await route.abort();
  });
  const click = async target => touch ? target.tap() : target.click();
  const step = n => page.locator('#w_steps .step').nth(n-1);
  const title = page.locator('#help_title');
  const help = async target => {
    const before = posts.length;
    await click(target);
    await title.waitFor();
    assert.match(await page.locator('#help_remote').innerText(), /Face ID/);
    assert.match(await page.locator('#help_stop').innerText(), /Kopiere kein Passwort|Do not copy passwords/);
    assert.equal(await page.locator('#help input,#help a,#help textarea').count(), 0);
    assert.ok(await page.locator('#help').evaluate(d => d.scrollWidth <= d.clientWidth + 1));
    await click(page.locator('#help_close'));
    await title.waitFor({state:'hidden'});
    assert.equal(posts.length, before);
  };
  const load = async v => {
    version = v;
    await page.goto(root + 'index.html?v=' + v);
    await step(5).waitFor();
    assert.equal(await page.locator('#w_steps .step.ok').count(), 4);
    assert.equal(await step(6).locator('button').count(), 0);
    assert.match(await page.locator('#installed_version').innerText(), new RegExp(v.replaceAll('.', '\\.')));
  };
  const unavailable = async () => {
    const frame = page.frameLocator('#vnc');
    const canvas = frame.locator('canvas');
    await canvas.waitFor();
    // Model the reported limitation, never access a real clipboard or platform authenticator.
    assert.equal(await frame.locator('input[type=password]').count(), 0);
    assert.equal(await canvas.evaluate(c => c.dispatchEvent(new Event('paste',{cancelable:true}))), false);
    assert.equal(await step(6).locator('button').count(), 0);
    assert.notEqual(await page.locator('#health').getAttribute('data-level'), 'good');
  };
  try {
    await load('0.4.6');
    await click(step(5).locator('button').first());
    await unavailable();
    assert.equal(await page.locator('#v_help').count(), 0);
    await load('0.4.7');  // same synthetic server state, an active sign-in is never restarted
    if (touch) await click(page.locator('#b_open'));
    await unavailable();
    const target = page.locator('#v_help');
    const box = await target.boundingBox();
    assert.ok(box && box.x >= 0 && box.x + box.width <= width + 1);
    if (touch) {
      const bar = await page.locator('#bar').evaluate(el => el.scrollWidth <= el.clientWidth + 1);
      assert.ok(bar, 'toolbar overflow');
    }
    await help(target);
    if (touch) {
      await click(page.locator('#v_back'));
      await page.locator('#b_open').waitFor();
      assert.equal(active, true);
    }
    await help(step(5).locator('[aria-haspopup=dialog]'));
    assert.deepEqual(posts, ['api/setup/login']);
    await click(step(5).locator('button').first());
    await step(5).locator('.msg').waitFor();
    assert.match(await step(5).locator('.msg').innerText(), /Anmeldehilfe|Sign-in help/);
    assert.equal(await step(6).locator('button').count(), 0);
    await help(step(5).locator('[aria-haspopup=dialog]'));
    await click(step(5).locator('button').first());
    await unavailable();
    await help(page.locator('#v_help'));
    if (touch) await click(page.locator('#v_done'));
    else await click(step(5).locator('button').first());
    await step(5).locator('.msg').waitFor();
    assert.deepEqual(posts,['api/setup/login','api/login_done','api/setup/login','api/login_done']);
    await load('0.4.6');
    assert.equal(await page.locator('#v_help').count(), 0);
    assert.equal(await ctx.pages().length, 1);
    assert.deepEqual(unknown, []);
    assert.deepEqual(errors, []);
    console.log('PASS', width, height, language, '0.4.6 -> 0.4.7 -> 0.4.6, no activation');
  } finally { await ctx.close(); }
}

(async () => {
  const engine = process.argv[2] || 'chromium';
  assert.ok(['chromium','webkit'].includes(engine));
  const options = {headless:true};
  if (engine === 'chromium') {
    options.chromiumSandbox = true;
    if (process.env.LAB_CHROMIUM) options.executablePath = process.env.LAB_CHROMIUM;
    options.args = ['--disable-background-networking','--disable-sync','--disable-component-update',
                    '--host-resolver-rules=MAP * ~NOTFOUND'];
  }
  const browser = await (engine === 'webkit'?webkit:chromium).launch(options);
  try {
    console.log(engine, browser.version());
    for (const profile of [[390,844,'de',true],[320,568,'de',true],[412,915,'en',true],
                          [844,390,'de',true],[1366,900,'de',false]]) {
      await exercise(browser,...profile);
    }
  } finally { await browser.close(); }
})().catch(err => {console.error(err.message.slice(0,450)); process.exitCode = 1;});
