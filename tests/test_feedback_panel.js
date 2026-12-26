// Offline tests: the panel shows every running action at once, starts it only once and never claims
// success early. Actual panel script, synthetic DOM, a clock that is moved by hand.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const { test } = require('node:test');
const html = process.env.YTM_PANEL_TEST_HTML || fs.readFileSync(
  path.join(__dirname, '../ytm_cookie_sync/rootfs/app/index.html'), 'utf8');
const source = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const settle = async () => { for (let i = 0; i < 60; i++) await Promise.resolve(); };
const ALL_OK = {ma:'ok', po:'ok', token:'ok', email:'ok', signin:'ok', active:'missing'};

function panel({steps = {}, status = {}, language = 'de', top} = {}) {
  const elements = new Map(), posts = [], timers = [], data = {
    status: {status:'dry_run', message:'synthetic', dry_run:true, login_active:false, language,
             browser_session:'unknown', provider_state:'unknown', op:{seq:1, action:null, state:'idle', message:''}, ...status},
    setup: {complete:false, csrf:'nonce', steps:{...ALL_OK, ...steps}, ma_slug:'d5369777_music_assistant',
            ma_target:'ma:8095', env_error:'', job:{}},
    reply: async () => ({ok:true}), confirm: true };
  let now = 0, confirmations = 0;
  const element = id => {
    if (!elements.has(id)) {
      let inner = '';
      const e = {style:{}, dataset:{}, textContent:'', value:'', writes:0};
      Object.defineProperty(e, 'innerHTML', {get:() => inner, set:v => { inner = v; e.writes++; }});
      elements.set(id, e);
    }
    return elements.get(id);
  };
  const context = vm.createContext({
    document:{getElementById:element}, navigator:{language}, location:{pathname:'/api/hassio_ingress/x/'},
    window:{top: top || {}}, confirm:() => { confirmations++; return data.confirm; },
    setTimeout:(f, ms) => timers.push({f, at:now + ms}), clearTimeout:id => { if (timers[id - 1]) timers[id - 1].f = null; },
    setInterval:() => 0,
    fetch:async (url, o = {}) => {
      if (o.method === 'POST') { posts.push({url, body:o.body && JSON.parse(o.body)}); return {ok:true, json:() => data.reply(url)}; }
      if (data.down) throw new Error('down');
      return {ok:true, json:async () => structuredClone(url.endsWith('api/setup') ? data.setup : data.status)};
    }});
  vm.runInContext(source, context);
  const p = {element, posts, data, context, run:cmd => vm.runInContext(cmd, context), confirmations:() => confirmations,
    steps:() => element('w_steps').innerHTML, health:() => [element('health').dataset.level, element('health').textContent],
    step:n => element('w_steps').innerHTML.split('<div class="step ')[n],
    async wait(seconds) {
      for (const end = now + seconds * 1000; now < end;) {
        now += 500;
        for (const t of timers) if (t.f && t.at <= now) { const f = t.f; t.f = null; f(); }
        await settle();
      }
    },
    op(state, action, message = '', detail = '') { return data.status.op = {seq:data.status.op.seq + 1, action, state, message, detail}; }};
  return p;
}
const deferred = () => { let done; const promise = new Promise(r => { done = r; }); return {promise, done}; };
// step number, action, call as in the button, steps before, running text
const ACTIONS = [
  [1, 'start_ma', "setup('start_ma')", {ma:'stopped'}, /wird gestartet/],
  [2, 'install_po', "setup('install_po')", {po:'missing'}, /installiert und gestartet/],
  [3, 'save_token', "setup('save_token',{token:'synthetic'})", {token:'missing'}, /Token wird geprüft und gespeichert/],
  [4, 'save_email', "setup('save_email',{email:'a@example.invalid'})", {email:'missing'}, /E-Mail-Adresse wird geprüft und gespeichert/],
  [5, 'login', "setup('login')", {signin:'missing'}, /Anmeldefenster wird geöffnet/],
  [6, 'finish', "setup('finish')", {}, /Wird aktiviert/],
];

for (const [n, action, call, steps, text] of ACTIONS) {
  test(`${action}: shown at once, sent once in 10 s, unlocked on success and on failure`, async () => {
    for (const good of [true, false]) {
      const p = panel({steps}), answer = deferred();
      await settle();
      assert.doesNotMatch(p.steps(), /class="busy"|disabled/);
      p.data.reply = () => answer.promise;
      const first = p.run(call);
      assert.match(p.step(n), /class="busy"/);          // in the same turn as the click
      assert.match(p.step(n), text);
      assert.doesNotMatch(p.step(n), /^ok/);
      assert.equal((p.steps().match(/<button(?![^>]*disabled)/g) || []).length, 0);
      p.run(call); p.run(call); p.run("act('login')");
      await p.wait(10);
      p.run(call);
      assert.equal(p.posts.length, 1);
      assert.match(p.step(n), /class="busy"/);          // polling in between does not end it
      assert.deepEqual(p.health()[0], 'neutral');
      const sync = action.startsWith('save_');
      if (good) p.data.setup.steps = {...ALL_OK, signin: action === 'login' ? 'missing' : 'ok'};
      answer.done(good ? {ok:true, op:p.op(sync ? 'done' : 'running', action)} : {ok:false, message:'internal', op:p.op('error', action, 'internal')});
      await first; await settle();
      if (good && !sync) {                              // the app is still working on it
        assert.match(p.step(n), /class="busy"/);
        await p.wait(8);
        p.run(call);
        assert.equal(p.posts.length, 1);
        p.op('done', action);
        await p.wait(2);
      }
      assert.doesNotMatch(p.steps(), /class="busy"| disabled/);
      if (good && action !== 'login' && action !== 'finish') assert.match(p.step(n), /^ok/);
      if (!good) {
        assert.match(p.step(n), /class="msg">.*erneut versuchen/);
        assert.doesNotMatch(p.step(n), /^ok/);
        p.run(call);                                    // a second try is possible
        assert.equal(p.posts.length, 2);
        assert.doesNotMatch(p.steps(), /class="msg"/);
      }
    }
  });
}

test('an open sign-in window is never labelled as finished', async () => {
  const p = panel({steps:{signin:'missing'}});
  await settle();
  p.data.status.login_active = p.data.setup.login_active = true;
  await p.run('load()');
  assert.match(p.step(5), /noch nicht abgeschlossen/);
  assert.match(p.step(5), />Ich bin angemeldet – jetzt prüfen</);
  assert.doesNotMatch(html, /Anmeldung abgeschlossen'|Sign-in finished'/);
  p.data.status.login_detected = true;
  await p.run('load()');
  assert.match(p.step(5), /Anmeldung erkannt/);
  p.data.reply = async () => ({ok:true, op:p.op('running', 'login_done')});
  p.run("act('login_done')"); p.run("act('login_done')");
  assert.match(p.step(5), /Anmeldung wird geprüft/);
  await settle();
  assert.equal(p.posts.length, 1);
  p.data.status.login_active = p.data.setup.login_active = false;
  p.op('error', 'login_done', 'not_signed_in');
  await p.wait(2);
  assert.match(p.step(5), /keine YouTube-Music-Anmeldung gefunden.*Anmeldehilfe/);
  assert.doesNotMatch(p.step(5), /erneut versuchen/);
  assert.match(p.step(5), />Anmeldung starten</);
});


test('step 5 help is local, works in both languages and has no credential controls', async () => {
  const block = html.match(/<dialog id="help"[\s\S]*?<\/dialog>/)[0];
  assert.doesNotMatch(block, /<input|<textarea|href=|action=|<iframe/);
  assert.doesNotMatch(source, /navigator\.(clipboard|credentials)|window\.open\(/);
  for (const language of ['de', 'en']) {
    const p = panel({steps:{signin:'missing'}, language});
    let shown = 0;
    p.element('help').showModal = () => { shown++; };
    await settle();
    assert.match(p.step(5), /aria-haspopup="dialog"/);
    p.run('showHelp()');
    assert.equal(shown, 1);
    assert.match(p.element('help_remote').textContent, /Face ID/);
    assert.match(p.element('help_stop').textContent, /Kopiere kein Passwort|Do not copy passwords/);
    assert.match(p.element('help_prompt').textContent, /Falls Google|If Google/);
    assert.equal(p.posts.length, 0);
    assert.doesNotMatch(p.step(6), /setup\('finish'/);
  }
});

test('step 5 stays unverified on contradictory reads and a failed check cannot activate', async () => {
  for (const issue of ['open', 'detected', 'not_signed_in', 'signin_unclear']) {
    const p = panel({status:{status:'ok', dry_run:false, browser_session:'signed in',
      provider_state:'ok', browser_checked:'before', last_ok:'before'}});
    await settle();
    if (issue === 'open') p.data.status.login_active = true;
    else if (issue === 'detected') p.data.status.login_detected = true;
    else p.op('error', 'login_done', issue);
    await p.run('load()');
    assert.doesNotMatch(p.step(5), /^ok/);
    assert.doesNotMatch(p.step(6), /setup\('finish'/);
    assert.notEqual(p.health()[0], 'good');
    if (issue === 'signin_unclear') assert.match(p.step(5), /unbestätigt/);
    await p.run("setup('finish')");
    assert.equal(p.posts.length, 0);
    assert.equal(p.confirmations(), 0);
    p.data.status.login_active = p.data.status.login_detected = false;
    p.op('done', 'login_done');
    await p.run('load()');
    assert.match(p.step(5), /^ok/);
    assert.match(p.step(6), /setup\('finish'/);
    assert.equal(p.posts.length, 0);
  }
});

test('no answer within two minutes unlocks the button and says so', async () => {
  const p = panel({steps:{token:'missing'}});
  await settle();
  p.data.reply = () => new Promise(() => {});
  p.run("setup('save_token',{token:'synthetic'})");
  await p.wait(115);
  assert.match(p.step(3), /class="busy"/);
  await p.wait(10);
  assert.doesNotMatch(p.steps(), /class="busy"/);
  assert.match(p.step(3), /Noch keine Antwort/);
  p.run("setup('save_token',{token:'synthetic'})");
  assert.equal(p.posts.length, 2);
});

test('after a missing answer the button stays locked while the app still works', async () => {
  const p = panel({steps:{token:'missing'}});
  await settle();
  p.data.reply = () => { p.op('running', 'save_token'); return new Promise(() => {}); };
  p.run("setup('save_token',{token:'synthetic'})");
  await p.wait(125);
  assert.match(p.step(3), /class="busy"/);
  p.run("setup('save_token',{token:'synthetic'})");
  assert.equal(p.posts.length, 1);
  p.op('done', 'save_token'); p.data.setup.steps.token = 'ok';
  await p.wait(2);
  assert.match(p.step(3), /^ok/);
  assert.doesNotMatch(p.steps(), /class="busy"|class="msg"/);
});

test('a second window shows the running action and starts nothing', async () => {
  const p = panel({steps:{po:'missing'}, status:{op:{seq:5, action:'install_po', state:'running', message:''}}});
  await settle();
  assert.match(p.step(2), /class="busy"/);
  p.run("setup('install_po')");
  assert.equal(p.posts.length, 0);
  assert.equal(p.confirmations(), 0);
});

test('an action from another window is shown here too, even while typing', async () => {
  const p = panel({steps:{email:'missing'}});
  await settle();
  p.run("typing = true; drafts.i_email = 'a@example'");
  p.op('running', 'save_email');
  await p.run('load()');
  assert.match(p.step(4), /class="busy"/);
  assert.equal(p.element('i_email').value, 'a@example');
});

test('an older answer that arrives late does not unlock', async () => {
  const p = panel({status:{op:{seq:9, action:'finish', state:'running', message:''}}});
  await settle();
  p.run("takeOp({seq:4, action:'save_email', state:'done', message:''})");
  assert.equal(p.run('busyAction()'), 'finish');
});

test('activation: never green while it runs, then overview with free navigation', async () => {
  const p = panel();
  await settle();
  p.data.reply = async () => ({ok:true, op:p.op('running', 'finish')});
  // The provider already answers "ok" while the app is still saving live mode.
  Object.assign(p.data.status, {dry_run:false, status:'ok', browser_session:'signed in', provider_state:'ok', browser_checked:'x', last_ok:'x'});
  p.run("setup('finish')");
  await p.wait(6);
  assert.deepEqual(p.health(), ['neutral', p.run('L.running.finish')]);
  assert.doesNotMatch(p.step(6), /^ok/);
  p.data.setup = {complete:true, csrf:'nonce'};       // read just before the result is reported
  await p.wait(2);
  assert.equal(p.element('w_title').textContent, 'YTM Cookie Sync einrichten');
  assert.match(p.step(6), /class="busy"/);
  p.op('done', 'finish');
  await p.wait(2);
  assert.equal(p.health()[0], 'good');
  assert.equal(p.element('w_title').textContent, 'Einrichtungsübersicht');
  p.run('toggleManual()');
  assert.equal(p.element('wiz').style.display, 'none');
  for (const id of ['b_login', 'b_done', 'b_check', 'b_refresh']) assert.equal(p.element(id).disabled, false);
  p.run('toggleManual()');
  assert.equal(p.element('wiz').style.display, 'block');
});

test('a failed activation names the reason, stays in test mode and can be repeated', async () => {
  const p = panel();
  await settle();
  p.data.reply = async () => ({ok:true, op:p.op('running', 'finish')});
  p.run("setup('finish')");
  await p.wait(5);
  p.op('error', 'finish', 'finish_failed', 'Provider <b>weg</b>');
  await p.wait(2);
  assert.match(p.step(6), /Testmodus bleibt an\. Provider &lt;b&gt;weg&lt;\/b&gt; Du kannst es erneut versuchen/);
  assert.equal(p.health()[0], 'neutral');
  p.run("setup('finish')");
  assert.equal(p.posts.length, 2);
});

test('manual buttons: same lock, spinner and result', async () => {
  const p = panel();
  await settle();
  p.run('toggleManual()');
  assert.equal(p.element('op_msg').innerHTML, '');
  p.data.reply = async () => ({ok:true, op:p.op('running', 'check')});
  p.run("act('check')"); p.run("act('check')"); p.run('confirmRefresh()');
  assert.match(p.element('op_msg').innerHTML, /class="busy">Wird geprüft/);
  for (const id of ['b_login', 'b_done', 'b_check', 'b_refresh']) assert.equal(p.element(id).disabled, true);
  await p.wait(7);
  assert.equal(p.posts.length, 1);
  assert.equal(p.confirmations(), 0);
  p.op('done', 'check');
  await p.wait(2);
  assert.match(p.element('op_msg').innerHTML, /Ergebnis steht in der Statuszeile/);
  assert.equal(p.element('b_check').disabled, false);
  assert.equal(p.element('b_done').textContent, 'Anmeldung prüfen');
});

test('declining the question changes nothing', async () => {
  const p = panel();
  await settle();
  p.data.confirm = false;
  await p.run("setup('finish')");
  assert.equal(p.posts.length, 0);
  assert.doesNotMatch(p.steps(), /class="busy"/);
});

test('typed values survive a failed attempt; unchanged polls do not rebuild the fields', async () => {
  const p = panel({steps:{email:'missing'}});
  await settle();
  const writes = p.element('w_steps').writes;
  await p.run('load()'); await p.run('load()');
  assert.equal(p.element('w_steps').writes, writes);
  p.run("drafts.i_email = 'a@example'; typing = true");   // phones may keep the focus in the field
  p.data.reply = async () => ({ok:false, message:'email', op:p.op('error', 'save_email', 'email')});
  await p.run("setup('save_email',{email:'a@example'})");
  assert.equal(p.element('i_email').value, 'a@example');
  assert.match(p.step(4), /gültige E-Mail-Adresse/);
  p.data.reply = async () => ({ok:true, op:p.op('done', 'save_email')});
  await p.run("setup('save_email',{email:'a@example.invalid'})");
  assert.equal(p.element('i_email').value, '');
  assert.equal(p.run('drafts.i_email'), undefined);
});

test('lost connection during an action does not lock the panel', async () => {
  const p = panel({steps:{token:'missing'}});
  await settle();
  p.data.reply = async () => { p.data.down = true; throw new Error('down'); };
  await p.run("setup('save_token',{token:'synthetic'})");
  assert.equal(p.run('busyAction()'), null);
  assert.deepEqual(p.health(), ['neutral', 'Status nicht abrufbar']);
  assert.match(p.step(3), /fehlgeschlagen\. Du kannst es erneut versuchen/);
});

test('lost status requests do not unlock a running action', async () => {
  const p = panel({steps:{signin:'missing'}});
  await settle();
  p.data.reply = async () => ({ok:true, op:p.op('running', 'login')});
  await p.run("setup('login')");
  p.data.down = true;
  for (let i = 0; i < 3; i++) {
    await p.run('load()');
    assert.match(p.step(5), /class="busy"/);
    assert.equal((p.steps().match(/<button(?![^>]*disabled)/g) || []).length, 0);
    assert.deepEqual(p.health(), ['neutral', 'Status nicht abrufbar']);
    p.run("setup('login')"); p.run("act('login')");
  }
  assert.equal(p.posts.length, 1);
  await p.wait(1.5);                                    // so that limit and polls never fall together
  p.data.down = false;
  await p.run('load()');
  for (let i = 0; i < 260; i++) {                       // back in contact: the time limit is called off
    await p.wait(0.5);
    assert.match(p.step(5), /class="busy"/);
  }
  p.op('error', 'login', 'login_failed');
  await p.run('load()');
  assert.match(p.step(5), /class="msg"/);
  assert.doesNotMatch(p.steps(), /class="busy"| disabled/);
});

test('an app that stays away unlocks after two minutes; its return shows the result instead', async () => {
  const p = panel({steps:{po:'missing'}});
  await settle();
  p.data.reply = async () => ({ok:true, op:p.op('running', 'install_po')});
  await p.run("setup('install_po')");
  p.data.down = true;
  await p.run('load()');
  await p.wait(110);
  await p.run('load()');
  assert.match(p.step(2), /class="busy"/);
  await p.wait(15);
  assert.doesNotMatch(p.steps(), /class="busy"| disabled/);
  assert.match(p.step(2), /Noch keine Antwort/);
  p.data.down = false; p.op('error', 'install_po', 'app_failed');
  await p.run('load()');
  assert.match(p.step(2), /class="msg"/);
  assert.doesNotMatch(p.steps(), /Noch keine Antwort/);
  p.data.setup.steps.po = 'ok'; p.op('done', 'install_po');
  await p.run('load()');
  assert.match(p.step(2), /^ok/);
  assert.doesNotMatch(p.steps(), /class="msg"/);
});

test('a restarted app ends the display, an answer asked for earlier does not', async () => {
  const p = panel({steps:{signin:'missing'}});
  await settle();
  p.op('running', 'login'); await p.run('load()');
  p.data.status.op = {seq:0, action:null, state:'idle', message:''};
  await p.run('load()');
  assert.equal(p.run('busyAction()'), null);

  const q = panel({steps:{signin:'missing'}}), slow = deferred();
  await settle();
  const old = structuredClone(q.data.status), fetch = q.context.fetch;
  q.context.fetch = async () => { await slow.promise; return {ok:true, json:async () => old}; };
  const read = q.run('load()');                         // asked before the click
  q.context.fetch = fetch;
  q.data.reply = async () => ({ok:true, op:q.op('running', 'login')});
  q.run("setup('login')");
  await settle();
  slow.done(); await read;
  assert.equal(q.run('busyAction()'), 'login');
  await settle();
  assert.match(q.step(5), /class="busy"/);
});

test('Music Assistant link follows the Home Assistant version', async () => {
  const top = panels => ({document:{querySelector:() => ({hass:{panels}})}});
  for (const [t, wanted] of [[top({app:{}}), '/app/'], [top({hassio:{}, app:{}}), '/app/'], [top({hassio:{}}), '/hassio/ingress/'], [{}, '/app/']]) {
    const p = panel({steps:{token:'missing'}, top:t});
    await settle();
    assert.ok(p.step(3).includes(`href="${wanted}d5369777_music_assistant" target="_top"`), wanted);
    assert.doesNotMatch(p.steps(), /<a[^>]*><button/);
  }
});
test('German and English have the same texts', () => {
  const p = panel();
  assert.equal(p.run("JSON.stringify([Object.keys(I18N.en).sort(), Object.keys(I18N.en.running).sort()])"),
               p.run("JSON.stringify([Object.keys(I18N.de).sort(), Object.keys(I18N.de.running).sort()])"));
});
