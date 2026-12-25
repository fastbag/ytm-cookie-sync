// Offline tests for the actual panel script, with a synthetic DOM and HTTP responses.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const { test } = require('node:test');
const html = process.env.YTM_PANEL_TEST_HTML || fs.readFileSync(
  path.join(__dirname, '../ytm_cookie_sync/rootfs/app/index.html'), 'utf8');
const source = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function panel({complete = false, dry_run = true, status = 'login_required'} = {}) {
  const elements = new Map(), posts = [], confirmations = [];
  const data = {
    status: { status, dry_run, login_active: false, language:'en', message:'synthetic' },
    setup: { complete, csrf:'synthetic-nonce', language:'en', steps:{
      ma:'missing', po:'missing', token:'ok', email:'ok', signin:'missing', active:'missing'
    }, ma_slug:null, ma_target:'', env_error:'', job:{} },
    failed: false,
  };
  const element = id => {
    if (!elements.has(id)) elements.set(id, {style:{},textContent:'',innerHTML:'',value:''});
    return elements.get(id);
  };
  const context = vm.createContext({
    document:{getElementById:element}, navigator:{language:'en'},
    location:{pathname:'/api/hassio_ingress/synthetic/'},
    confirm: text => { confirmations.push(text); return true; },
    setTimeout:()=>0, setInterval:()=>0,
    fetch: async (url, opts={}) => {
      if (opts.method === 'POST') {
        posts.push({url, body:opts.body});
        return {ok:true,json:async()=>({ok:true})};
      }
      if (url.endsWith('api/setup') && data.failed) throw new Error('wizard unavailable');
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
test('existing active installations keep automatic re-login and normal controls', async () => {
  const p = panel({complete:true,dry_run:false});
  await p.run('load()');
  for(const id of controls) assert.equal(p.element(id).style.display,'');
  assert.equal(p.element('b_mode').style.display,'none');
  assert.equal(p.posts.length,1);
  assert.match(p.posts[0].url,/\/api\/login$/);
  await p.run('load()');
  assert.equal(p.posts.length,1);
});
