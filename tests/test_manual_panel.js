// Offline tests for the actual panel script, with a synthetic DOM and HTTP responses.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const { test } = require('node:test');
const html = process.env.YTM_PANEL_TEST_HTML || fs.readFileSync(
  path.join(__dirname, '../ytm_cookie_sync/rootfs/app/index.html'), 'utf8');
const source = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function panel({complete = false, dry_run = true, status = 'login_required', language = 'en',
                browser_session = 'unknown', provider_state = 'unknown', browser_checked = null, last_ok = null, addon_version = null} = {}) {
  const elements = new Map(), posts = [], confirmations = [];
  const data = {
    status: { status, dry_run, login_active: false, language, message:'synthetic', browser_session, provider_state, browser_checked, last_ok, addon_version },
    setup: { complete, csrf:'synthetic-nonce', language:'en', steps:{
      ma:'missing', po:'missing', token:'ok', email:'ok', signin:'missing', active:'missing'
    }, ma_slug:null, ma_target:'', env_error:'', job:{} },
    failed: false,
  };
  const element = id => {
    if (!elements.has(id)) elements.set(id, {style:{},dataset:{},textContent:'',innerHTML:'',value:''});
    return elements.get(id);
  };
  const context = vm.createContext({
    document:{getElementById:element}, navigator:{language},
    location:{pathname:'/api/hassio_ingress/synthetic/'},
    confirm: text => { confirmations.push(text); return true; },
    setTimeout:()=>0, clearTimeout:()=>{}, setInterval:()=>0,
    fetch: async (url, opts={}) => {
      if (opts.method === 'POST') {
        posts.push({url, body:opts.body});
        return {ok:true,json:async()=>({ok:true})};
      }
      if (url.endsWith('api/setup') && data.failed) throw new Error('wizard unavailable');
      if (url.endsWith('api/status') && data.statusFailed) throw new Error('status unavailable');
      return {ok:true,json:async()=> url.endsWith('api/setup')?data.setup:data.status};
    }
  });
  vm.runInContext(source, context);
  return {element,posts,confirmations,data,run:cmd=>vm.runInContext(cmd,context)};
}
const controls = ['b_login','b_done','b_check','b_refresh'];
test('manual dry-run restores all four original controls without changing setup', async () => {
  const p = panel();
  await p.run('load()');
  assert.equal(p.element('wiz').style.display,'block');
  assert.equal(p.element('b_mode').textContent,'Manual setup');
  for(const id of controls) assert.equal(p.element(id).style.display,'none');
  p.run('toggleManual()');
  assert.equal(p.element('wiz').style.display,'none');
  assert.equal(p.element('manual_hint').style.display,'block');
  assert.equal(p.element('b_mode').textContent,'Show setup wizard');
  for(const id of controls) assert.equal(p.element(id).style.display,'');
  await p.run('load()'); // periodic status update must not reset display choice
  assert.equal(p.element('wiz').style.display,'none');
  assert.equal(p.posts.length,0); // neither view-switch nor polling starts login or changes settings
  p.run('toggleManual()');
  assert.equal(p.element('wiz').style.display,'block');
  assert.match(p.element('w_steps').innerHTML,/No matching Music Assistant app detected/);
  assert.equal(p.posts.length,0);
});
test('manual dry-run renew remains explicit and confirms verification-only behavior', async () => {
  const p = panel();
  await p.run('load()'); p.run('toggleManual()');
  await p.run('confirmRefresh()');
  assert.match(p.confirmations.at(-1),/without sending cookies in test mode/);
  assert.equal(p.posts.length,1);
  assert.match(p.posts[0].url,/\/api\/refresh$/);
  await p.run('setup("finish", {confirm:true})');
  assert.equal(p.posts.length,1); // clamped wizard action cannot run from manual view
});
test('unavailable wizard endpoint falls back to original controls', async () => {
  const p = panel();
  await p.run('load()');
  p.data.failed = true;
  await p.run('load()');
  for(const id of controls) assert.equal(p.element(id).style.display,'');
  assert.equal(p.element('wiz').style.display,'none');
  assert.equal(p.posts.length,0); // failed detection cannot auto-start in test mode
});
test('completed active overview shows six read-only steps and exact green German status', async () => {
  const p = panel({complete:true,dry_run:false,status:'ok',language:'de',
                   browser_session:'signed in',provider_state:'ok',
                   browser_checked:'2026-12-25T14:00:00+00:00',last_ok:'2026-12-25T14:00:00+00:00'});
  await p.run('load()');
  assert.equal(p.element('health').dataset.level,'good');
  assert.equal(p.element('health').textContent,'Eingeloggt · Browser angemeldet · Provider OK');
  assert.equal(p.element('wiz').style.display,'block');
  assert.equal(p.element('w_title').textContent,'Einrichtungsübersicht');
  const overview = p.element('w_steps').innerHTML;
  assert.equal((overview.match(/class="step /g)||[]).length,6);
  assert.doesNotMatch(overview,/<button|<input|onclick|synthetic-nonce|@/);
  assert.match(overview,/nicht separat erneut geprüft/);
  for(const id of controls) assert.equal(p.element(id).style.display,'none');
  assert.equal(p.element('b_mode').textContent,'Manuelle Ansicht');
  assert.equal(p.posts.length,0);
  p.run('toggleManual()');
  for(const id of controls) assert.equal(p.element(id).style.display,'');
  assert.equal(p.element('wiz').style.display,'none');
  p.run('toggleManual()');
  assert.equal(p.element('wiz').style.display,'block');
  assert.equal(p.posts.length,0);
});
test('completed overview renders honest provider failure with browser still signed in', async () => {
  const p = panel({complete:true,dry_run:false,status:'ma_error',language:'de',
                   browser_session:'signed in',provider_state:'unknown',browser_checked:'verified'});
  await p.run('load()');
  assert.equal(p.element('health').dataset.level,'bad');
  assert.equal(p.element('health').textContent,'Providerfehler · Browser angemeldet · Provider nicht OK');
  assert.equal(p.element('wiz').style.display,'block');
  assert.equal(p.posts.length,0);
});
test('signed-out overview is red, passive poll never opens the browser', async () => {
  const p = panel({complete:true,dry_run:false,status:'login_required',
                   browser_session:'signed out',provider_state:'unknown'});
  await p.run('load()');
  assert.equal(p.element('health').dataset.level,'bad');
  assert.equal(p.element('health').textContent,'Signed out · Browser signed out');
  assert.equal(p.posts.length,0);
  p.run('toggleManual()');
  await p.run('load()');
  assert.equal(p.posts.length,0);
  await p.run('act("login")');
  assert.equal(p.posts.length,1);
  assert.match(p.posts[0].url,/\/api\/login$/);
});
test('a refused Music Assistant token is named, also in test mode', async () => {
  for (const dry_run of [false, true]) {
    const p = panel({complete:true,dry_run,status:'ma_error',language:'de',browser_session:'signed in',
                     provider_state:'token refused',browser_checked:'verified',last_ok:'verified'});
    await p.run('load()');
    assert.equal(p.element('health').dataset.level,'bad');
    assert.equal(p.element('health').textContent,'Music-Assistant-Token abgelaufen oder ungültig · Neues eintragen');
    assert.equal(p.posts.length,0);
  }
});
test('signed-out browser is not red while Music Assistant runs on its own session', async () => {
  const p = panel({complete:true,dry_run:false,status:'ok',language:'de',browser_session:'signed out',
                   provider_state:'ok',last_ok:'verified'});
  await p.run('load()');
  assert.equal(p.element('health').dataset.level,'neutral');
  assert.equal(p.element('health').textContent,'YouTube Music funktioniert · Browser abgemeldet');
  assert.equal(p.posts.length,0);
});
test('unknown, test mode, verifying and missing timestamps never falsely turn green', async () => {
  const cases = [
    {dry_run:true,status:'ok',browser_session:'signed in',provider_state:'ok',browser_checked:'verified',last_ok:'verified'},
    {dry_run:false,status:'ok',browser_session:'unknown',provider_state:'ok',last_ok:'verified'},
    {dry_run:false,status:'ok',browser_session:'signed in',provider_state:'ok'},
    {dry_run:false,status:'refreshing',browser_session:'signed in',provider_state:'ok',browser_checked:'verified',last_ok:'verified'},
    {dry_run:false,status:'provider_disabled',browser_session:'signed in',provider_state:'disabled',browser_checked:'verified'},
  ];
  for (const state of cases) {
    const p = panel({complete:true,...state});
    await p.run('load()');
    assert.equal(p.element('health').dataset.level,'neutral');
    assert.equal(p.posts.length,0);
  }
});
test('a failed live status read removes stale green immediately', async () => {
  const p = panel({complete:true,dry_run:false,status:'ok',browser_session:'signed in',
                   provider_state:'ok',browser_checked:'verified',last_ok:'verified'});
  await p.run('load()');
  assert.equal(p.element('health').dataset.level,'good');
  assert.equal(p.element('health').textContent,'Signed in · Browser signed in · Provider OK');
  p.data.statusFailed = true;
  await p.run('load()');
  assert.equal(p.element('health').dataset.level,'neutral');
  assert.equal(p.element('health').textContent,'Status unavailable');
  assert.doesNotMatch(p.element('w_steps').innerHTML,/class="step ok"/);
  assert.equal(p.posts.length,0);
});

test('running version is shown in German and English, never the URL or stale value', async () => {
  const p = panel({complete:true,dry_run:false,status:'ok',language:'de', addon_version:'9.8.7',
                   browser_session:'signed in',provider_state:'ok',browser_checked:'verified',last_ok:'verified'});
  await p.run('load()');
  assert.equal(p.element('health').dataset.level,'good');
  assert.equal(p.element('installed_version').textContent,'Installierte Version: 9.8.7');
  p.data.status.addon_version = '1.2.3'; p.data.status.language = 'en';
  await p.run('load()');
  assert.equal(p.element('installed_version').textContent,'Installed version: 1.2.3');
  p.data.status.addon_version = '0.4.4b3';
  await p.run('load()');
  assert.equal(p.element('installed_version').textContent,'Installed version: 0.4.4b3');
  p.data.status.addon_version = '<script>';
  await p.run('load()');
  assert.equal(p.element('installed_version').textContent,'Installed version: unknown');
  p.data.status.addon_version = '1.2.3';
  await p.run('load()');
  assert.equal(p.element('installed_version').textContent,'Installed version: 1.2.3');
  p.data.statusFailed = true;     // a number shown before must not stay
  await p.run('load()');
  assert.equal(p.element('installed_version').textContent,'Installed version: unknown');
  assert.equal(p.element('health').dataset.level,'neutral');
  assert.equal(p.posts.length,0);
});

test('readme and changelog name the version of the manifest', () => {
  const read = file => fs.readFileSync(path.join(__dirname, '..', file), 'utf8');
  const version = read('ytm_cookie_sync/config.yaml').match(/^version: "([^"]+)"/m)[1];
  assert.equal(read('README.md').match(/^\*\*Version ([^*]+)\*\*/m)[1], version);
  assert.equal(read('ytm_cookie_sync/CHANGELOG.md').match(/^## (.+)$/m)[1], version);
});

test('panel address changes with every version, so older cached panels are bypassed', () => {
  const config = fs.readFileSync(path.join(__dirname, '../ytm_cookie_sync/config.yaml'), 'utf8');
  const version = config.match(/^version: "([^"]+)"/m)[1];
  assert.equal(config.match(/^ingress_entry: "?([^"\s]+)"?\s*$/m)[1], `index.html?v=${version}`);
});
