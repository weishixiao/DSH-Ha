// Reviewed fixture: real shipped controller/model; store/RPC boundaries adapted.
// Real scoped fixture with the ORIGINAL public 5-case assertion set plus a
// no-readback differential (6 tests total). Fixes per review:
// - the credential readback is stateful AND starts at the initial configured
//   state (an already-configured key reads back configured=true even after a
//   refused write — the refusal did not remove the existing key)
// - I1 propagates subscriber notifications (the store subscription chain works)
// - the retry reuses the same card (the outer reply holder is mutable)
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join, resolve } from 'node:path';
import test from 'node:test';
import { setImmediate as settle } from 'node:timers/promises';
import { runInNewContext } from 'node:vm';

if (!process.env.DSH_PREFIX) throw Error('Set DSH_PREFIX to the runtime under test');
const packages = join(resolve(process.env.DSH_PREFIX), 'node_modules/@deepseek-ai');
const pagePath = join(packages, 'dsh-client-ui-settings-web-search/lib/client.js');
const page = readFileSync(pagePath, 'utf8');

function block(source, anchor) {
  const start = source.indexOf(anchor);
  assert(start >= 0, `Missing shipped definition: ${anchor}`);
  const bodyStart = source.indexOf('{', start);
  let depth = 0, end = -1;
  for (let i = bodyStart; i < source.length; i++) {
    const c = source[i];
    if (c === '{') depth++;
    else if (c === '}') { depth--; if (depth === 0) { end = i + 1; break; } }
  }
  let stop = end;
  if (source[stop] === ')') stop += 1;
  if (source[stop] === ';') stop += 1;
  return source.slice(start, stop);
}

const assets = join(packages, 'dsh-web-frontend/dist/assets');
const entries = readdirSync(assets).filter(name => /^index-.*\.js$/.test(name));
assert.equal(entries.length, 1, 'One shipped frontend entry is required');
const frontendPath = join(assets, entries[0]);
const frontend = readFileSync(frontendPath, 'utf8');
function fblock(anchor) {
  const start = frontend.indexOf(anchor);
  assert(start >= 0, `Missing shipped definition: ${anchor}`);
  const bodyStart = frontend.indexOf('{', start);
  let depth = 0, end = -1;
  for (let i = bodyStart; i < frontend.length; i++) {
    const c = frontend[i];
    if (c === '{') depth++;
    else if (c === '}') { depth--; if (depth === 0) { end = i + 1; break; } }
  }
  let stop = end;
  if (frontend[stop] === ')') stop += 1;
  if (frontend[stop] === ';') stop += 1;
  return frontend.slice(start, stop);
}
const primitives = runInNewContext([
  'function JP(e){return typeof e==="function"?e():e}',
  'function WP(){return function(initial){let value=initial;const listeners=new Set();return{getState:()=>value,setState:(next)=>{value=next;for(const l of[...listeners])l()},subscribe:(l)=>{listeners.add(l);return()=>{listeners.delete(l)}}}}}',
  'function dT(){}',
  'function I1(list){for(const l of list)l()}',
  fblock('function ff('),
  fblock('var iI=class'),
  fblock('function nI('),
  fblock('function rI('),
  '({createSnapshotStore: ff, SettingsFormModel: iI, settingsNumberField: nI, settingsTextField: rI})',
].join('\n'), { console, queueMicrotask }, { filename: frontendPath });

const RealController = runInNewContext([
  block(page, 'const DEFAULT_API_KEY_REF='),
  block(page, 'const PROVIDER_IDS='),
  block(page, 'const MENU_ORDER='),
  block(page, 'var WebSearchCardController=class'),
  ';WebSearchCardController',
].join('\n'), {
  _deepseek_ai_dsh_client_ui_primitives: {
    SettingsFormModel: primitives.SettingsFormModel,
    settingsTextField: primitives.settingsTextField,
    settingsNumberField: primitives.settingsNumberField,
  },
  _deepseek_ai_dsh_client_store: { createSnapshotStore: primitives.createSnapshotStore },
}, { filename: pagePath });

function scope(base) {
  return {
    ...primitives.createSnapshotStore({
      status: 'ready', writable: true, revision: 1, base, value: base, user: {},
    }),
    mutate() { throw Error('A key-only edit must use credentials, not settings.mutate'); },
  };
}

// The original public 5-case fixture: configured starts at the initial state;
// an acknowledged write flips the Host to holding the key.
async function fixture(t, { configured = true, writes, readback } = {}) {
  const disposers = [];
  const waiters = new Set();
  const registrations = new Map();
  const writeReplies = [...writes];
  const calls = [];
  let closed = false;
  let hostHasKey = configured; // initial credential state
  const scope = (value) => ({
    ...primitives.createSnapshotStore({
      status: 'ready', writable: true, revision: 1, base: value, value, user: {},
    }),
    mutate() { throw Error('A key-only edit must use credentials, not settings.mutate'); },
  });
  const scopes = new Map([
    ['web', scope({ searchProvider: 'deepseek-official', fetchProvider: 'http' })],
    ['web-search-deepseek', scope({ apiKeyEnv: 'DEEPSEEK_API_KEY', baseURL: '', maxUses: 5 })],
    ['web-deepseek-api', scope({ apiKeyEnv: 'DEEPSEEK_API_KEY', baseURL: '', count: 10 })],
  ]);
  function close() {
    if (closed) return;
    closed = true;
    for (const waiter of waiters) { waiter.off(); waiter.resolve(); }
    waiters.clear();
    for (const dispose of disposers.reverse()) dispose?.();
  }
  t.after(close);
  const ctx = {
    on: () => () => {},
    effect(setup) {
      const dispose = setup();
      disposers.push(dispose);
      return dispose;
    },
    locale: { register: () => () => {}, bind: () => key => key },
    slots: {
      inject(name, mount) {
        assert.equal(name, 'plugins.item');
        return mount();
      },
      register(options, component) {
        assert.equal(options.name, 'plugins.item');
        const entry = { options, component };
        registrations.set(options.id, entry);
        return () => { registrations.delete(options.id); };
      },
    },
    configForms: {
      get(namespace) { return scopes.get(namespace); },
      whileServed(namespaces, mount) {
        if ([...namespaces].includes('web-search-deepseek')) assert.ok(true);
        return mount();
      },
    },
    remote: {
      $on: () => () => {},
      web: { async listProviders() { return { ok: true, value: { search: [{ id: 'deepseek-official' }], fetch: [{ id: 'http' }] } }; } },
      credentials: {
        async describe(refs) {
          assert.deepEqual([...refs], ['DEEPSEEK_API_KEY']);
          if (calls.length > 0 && readback) return readback();
          return { ok: true, value: { DEEPSEEK_API_KEY: { configured: hostHasKey, writable: true } } };
        },
        async set(ref, value) {
          calls.push({ ref, value });
          const result = writeReplies.shift();
          assert(result, 'Unexpected extra credential write');
          if (result.ok) hostHasKey = true;
          return result;
        },
      },
    },
  };
  // The actual shipped controller and SettingsFormModel own the save algorithm.
  // Scope/RPC and synchronous store notifications are explicit boundary adapters;
  // this fixture does not claim page-factory, DOM, persistence or Host execution.
  const card = new RealController({ web: scopes.get('web'), api: scopes.get('web-deepseek-api'),
                                   legacy: scopes.get('web-search-deepseek') }, ctx);
  t.after(async () => { card.dispose(); await settle(); });
  const store = card.store;
  await settle();
  assert.equal(store.getSnapshot().legacyKey?.configured, configured);
  assert.equal(store.getSnapshot().legacyKey?.writable, true);
  const actions = { edit: (field, text) => {
    assert.equal(field, 'apiKey');
    card.selection.actions().edit('legacyApiKey', text);
  }, save: () => card.save() };
  return { calls, state: () => store.getSnapshot(), edit: actions.edit, save: actions.save,
    async saveAndSettle() {
      await actions.save();
      await settle();
    } };
}

const REF = 'DEEPSEEK_API_KEY';
const DRAFT = 'fixture-replacement-not-a-real-key';
const ok = value => ({ ok: true, value });
const refused = () => ({ ok: false, error: { code: 'credential/rejected', message: 'fixture publication refused' } });
const described = configured => ok({ [REF]: { configured, writable: true } });

function retained(f) {
  assert.equal(f.state().legacyKey?.text, DRAFT, 'the staged draft text is retained');
  assert.equal(f.state().dirty, true);
  assert.equal(f.state().failed, true);
  assert.equal(f.state().saving, false);
}

function cleared(f) {
  assert.equal(f.state().legacyKey?.text, '', 'the acknowledged save clears draft text');
  assert.equal(f.state().dirty, false);
  assert.equal(f.state().failed, false);
  assert.equal(f.state().saving, false);
}

function submitted(f, count) {
  assert.deepEqual(f.calls, Array.from({ length: count }, () => ({ ref: REF, value: DRAFT })));
}

// ORIGINAL CASE 1: already-configured key, refused write keeps configured=true,
// draft retained, failed=true; retry with ok clears.
test('a refused key replacement preserves its draft despite an already configured key and retries without retyping',
{ timeout: 10000 }, async t => {
  const f = await fixture(t, { configured: true, writes: [refused(), ok(undefined)] });
  f.edit('apiKey', DRAFT);
  await f.saveAndSettle();
  submitted(f, 1);
  assert.equal(f.state().legacyKey?.configured, true, 'the already-configured key stays configured after a refusal');
  retained(f);
  await f.saveAndSettle();
  submitted(f, 2);
  cleared(f);
});

// ORIGINAL CASE 2: acknowledged write with a configured readback clears.
test('an acknowledged key write with a configured readback clears the staged value',
{ timeout: 10000 }, async t => {
  const f = await fixture(t, { configured: true, writes: [ok(undefined)] });
  f.edit('apiKey', DRAFT);
  await f.saveAndSettle();
  submitted(f, 1);
  assert.equal(f.state().legacyKey?.configured, true);
  cleared(f);
});

// ORIGINAL CASE 3: acknowledged write with an unconfigured readback retains.
test('an acknowledged write still retains its draft when the readback is unconfigured',
{ timeout: 10000 }, async t => {
  const f = await fixture(t, { configured: true, writes: [ok(undefined)], readback: () => described(false) });
  f.edit('apiKey', DRAFT);
  await f.saveAndSettle();
  submitted(f, 1);
  assert.equal(f.state().legacyKey?.configured, false);
  retained(f);
});

// ORIGINAL CASE 4: failed readback retains the draft for both a remote refusal
// and a local throw.
test('a failed readback retains the draft and releases saving for both a remote refusal and a local throw',
{ timeout: 10000 }, async t => {
  for (const readback of [
    () => ({ ok: false, error: { code: 'gateway/internal', message: 'fixture read unavailable' } }),
    () => { throw Error('fixture local read assembly fault'); },
  ]) {
    const f = await fixture(t, { configured: true, writes: [ok(undefined)], readback });
    f.edit('apiKey', DRAFT);
    await f.saveAndSettle();
    submitted(f, 1);
    assert.equal(f.state().legacyKey?.configured, true);
    retained(f);
  }
});

// ORIGINAL CASE 5: initially unconfigured key stays staged after refusal and
// the next explicit save configures it.
test('an initially unconfigured key stays staged after refusal and the next explicit save can configure it',
{ timeout: 10000 }, async t => {
  const f = await fixture(t, { configured: false, writes: [refused(), ok(undefined)] });
  f.edit('apiKey', DRAFT);
  await f.saveAndSettle();
  submitted(f, 1);
  assert.equal(f.state().legacyKey?.configured, false);
  retained(f);
  await f.saveAndSettle();
  submitted(f, 2);
  assert.equal(f.state().legacyKey?.configured, true);
  cleared(f);
});

// NEW DIFFERENTIAL: a refused write must not read the credential back — the
// readback cannot confirm a write the Host rejected. The pristine bundle calls
// describe even after a refused set (the bug); the candidate early-returns.
test('a refused key write never reads the credential back (no-readback differential)',
{ timeout: 10000 }, async t => {
  const calls = [];
  const writes = [];
  let hostHasKey = false;
  const ctx = {
    remote: {
      web: { async listProviders() { return { ok: true, value: { search: [{ id: 'deepseek-official' }], fetch: [{ id: 'http' }] } }; } },
      credentials: {
        async set(key, value) { writes.push([key, value]); return refused(); },
        async describe(names) { calls.push([...names]); return { ok: true, value: {} }; },
      },
    },
  };
  const scopes = {
    web: scope({ searchProvider: 'deepseek-official', fetchProvider: 'http' }),
    api: scope({ count: 10 }),
    legacy: scope({ apiKeyEnv: REF, baseURL: '', maxUses: 5 }),
  };
  const card = new RealController(scopes, ctx);
  t.after(async () => { card.dispose(); await settle(); });
  await settle();
  const before = calls.length;
  assert.equal(await card.writeKey('fixture-replacement-not-a-real-key'), false);
  assert.deepEqual(writes, [[REF, DRAFT]]);
  assert.equal(calls.length, before, 'a refused write must not read the credential back');
});
