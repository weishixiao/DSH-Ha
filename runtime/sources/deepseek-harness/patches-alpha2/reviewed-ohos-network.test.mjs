// Actual staged proxy + fetch-provider modules; network boundaries are recording
// stubs. Every URL is synthetic and undici.fetch is blocked as a tripwire.
import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
const proxyUrl = process.env.REVIEWED_OHOS_MODULE;
assert(proxyUrl, 'REVIEWED_OHOS_MODULE is required');
const fetchUrl = new URL('../../dsh-web-fetch-http/lib/index.js', proxyUrl).href;
const SIM = Symbol.for('dsh.go.ohos.sim');
const NET = Symbol.for('dsh.go.ohos.net');
const agents = [];
globalThis.__reviewedUndiciAgents = agents;
const virtualUndici = new URL('./.reviewed-undici.mjs', import.meta.url).href;
const guard = registerHooks({
  resolve(specifier, context, next) {
    return specifier === 'undici' ? { url: virtualUndici, shortCircuit: true } : next(specifier, context);
  },
  load(url, context, next) {
    if (url !== virtualUndici) return next(url, context);
    return { format: 'module', shortCircuit: true, source: `
      export class Agent { constructor(options) { this.options=options; globalThis.__reviewedUndiciAgents.push(this); } async close(){} }
      export class Pool extends Agent {} export class ProxyAgent extends Agent {}
      export async function fetch(){ throw new Error('OUTBOUND_NETWORK_TRIPWIRE'); }
    ` };
  },
});
const proxy = await import(proxyUrl);
const { HttpFetchProvider } = await import(fetchUrl);
test.after(() => { guard.deregister(); delete globalThis.__reviewedUndiciAgents; });

function setup(t, fetch = async () => { throw new Error('unexpected platform fetch'); }) {
  const sim = Object.getOwnPropertyDescriptor(globalThis, SIM);
  const previousNet = Object.getOwnPropertyDescriptor(globalThis, NET);
  const created = [], dispatches = [], closed = [], destroyed = [];
  const initial = {};
  let current = initial;
  const network = {
    dispatcher: initial, fetch,
    globalDispatcherApi: { getGlobalDispatcher: () => current, setGlobalDispatcher: value => { current = value; } },
    createDispatcher(options) {
      created.push(options);
      return {
        dispatch(options, handler) { dispatches.push({ options, handler }); return true; },
        async close() { closed.push(options); },
        async destroy(reason) { destroyed.push(reason); },
      };
    },
  };
  globalThis[SIM] = true;
  globalThis[NET] = network;
  t.after(() => {
    if (sim) Object.defineProperty(globalThis, SIM, sim); else delete globalThis[SIM];
    if (previousNet) Object.defineProperty(globalThis, NET, previousNet); else delete globalThis[NET];
  });
  return { network, initial, created, dispatches, closed, destroyed, current: () => current };
}
const limits = { timeoutMs: 1000, maxRedirects: 2, maxResponseBytes: 1000, maxBodyChars: 1000, userAgent: 'reviewed-fixture' };

test('OH proxy install lazily memoizes direct transport and restores previous dispatcher', async t => {
  const f = setup(t);
  const dispose = await proxy.installProxyFromEnvironment(new Map(), () => {});
  try {
    assert.equal(f.created.length, 0);
    const agent = f.current();
    assert.equal(agent.dispatch({ origin: 'https://alpha.invalid' }, {}), true);
    assert.equal(agent.dispatch({ origin: 'https://beta.invalid' }, {}), true);
    assert.deepEqual(f.created, [{ proxyEnv: {} }]);
  } finally { await dispose(); }
  assert.equal(f.current(), f.initial);
  assert.equal(f.network.dispatcher, f.initial);
  assert.equal(f.closed.length, 1);
});

test('OH routed dispatcher preserves TLS options and cancellation handler identities', async t => {
  const f = setup(t);
  const agent = await proxy.createRouteDispatcher(new Map([['HTTPS_PROXY', { value: 'http://proxy.invalid:8080' }]]), {});
  try {
    const controller = new AbortController();
    const cancel = () => {};
    const handler = { onConnect: cancel, onError() {} };
    const options = { origin: 'https://remote.invalid', path: '/fixture', signal: controller.signal,
      connect: { rejectUnauthorized: true, servername: 'remote.invalid' } };
    assert.equal(agent.dispatch(options, handler), true);
    assert.equal(f.dispatches[0].options, options);
    assert.equal(f.dispatches[0].options.signal, controller.signal);
    assert.equal(f.dispatches[0].options.connect.rejectUnauthorized, true);
    assert.equal(f.dispatches[0].handler, handler);
    assert.equal(f.dispatches[0].handler.onConnect, cancel);
    assert.deepEqual(f.created, [{ proxyEnv: { http_proxy: 'http://proxy.invalid:8080',
      https_proxy: 'http://proxy.invalid:8080', no_proxy: '' } }]);
    controller.abort();
    assert.equal(f.dispatches[0].options.signal.aborted, true);
  } finally { await agent.close(); }
});

test('destroy forwards its reason and closed dispatch reports both handler contracts', async t => {
  const f = setup(t);
  const agent = await proxy.createRouteDispatcher(new Map([['HTTP_PROXY', { value: 'http://proxy.invalid:8080' }]]), {});
  agent.dispatch({ origin: 'http://remote.invalid' }, {});
  const reason = new Error('fixture cancellation');
  await agent.destroy(reason);
  assert.deepEqual(f.destroyed, [reason]);
  let legacy, modern;
  assert.equal(agent.dispatch({ origin: 'http://remote.invalid' }, { onError(e) { legacy = e; } }), false);
  assert.equal(agent.dispatch({ origin: 'http://remote.invalid' }, { onResponseError(context, e) {
    assert.equal(context, null); modern = e;
  } }), false);
  await Promise.resolve();
  assert.equal(legacy.code, 'UND_ERR_CLOSED');
  assert.equal(modern.code, 'UND_ERR_CLOSED');
  assert.equal(f.created.length, 1, 'closed requests create no new platform dispatcher');
});

test('actual HTTP provider uses platform fetch and preserves request/signal contract', async t => {
  let seen;
  setup(t, async (url, options) => { seen = { url, options }; return new Response('plain fixture', {
    status: 200, headers: { 'content-type': 'text/plain; charset=utf-8' },
  }); });
  const signal = new AbortController().signal;
  const provider = new HttpFetchProvider(limits);
  const result = await provider.fetch({ url: 'https://fetch.invalid/path' }, signal);
  assert.equal(seen.url.href, 'https://fetch.invalid/path');
  assert.equal(seen.options.method, 'GET');
  assert.equal(seen.options.redirect, 'manual');
  assert.equal(seen.options.headers['user-agent'], 'reviewed-fixture');
  assert.equal(typeof seen.options.signal.addEventListener, 'function');
  assert.deepEqual(result.body, { kind: 'text', content: 'plain fixture' });
  assert.equal(result.statusCode, 200);
});

test('actual HTTP provider propagates cancellation to platform fetch and classifies it', async t => {
  let observed, entered;
  const ready = new Promise(resolve => { entered = resolve; });
  setup(t, async (_url, { signal }) => {
    observed = signal;
    entered();
    return await new Promise((resolve, reject) => {
      signal.addEventListener('abort', () => reject(signal.reason), { once: true });
    });
  });
  const controller = new AbortController();
  const pending = new HttpFetchProvider(limits).fetch({ url: 'https://cancel.invalid/' }, controller.signal);
  await ready;
  controller.abort(new Error('fixture abort'));
  await assert.rejects(pending, e => e.code === 'WEB_ABORTED');
  assert.equal(observed.aborted, true);
});

test('platform TLS failure remains a certificate failure with its cause retained', async t => {
  const certificate = Object.assign(new Error('fixture expired certificate'), { code: 'CERT_HAS_EXPIRED' });
  setup(t, async () => { throw certificate; });
  await assert.rejects(new HttpFetchProvider(limits).fetch({ url: 'https://tls.invalid/' }, new AbortController().signal), e => {
    assert.equal(e.code, 'WEB_FETCH_CERTIFICATE_INVALID');
    assert.equal(e.cause, certificate);
    return true;
  });
});

test('non-OH route still chooses undici without consulting the platform transport', async t => {
  const f = setup(t);
  delete globalThis[SIM];
  const count = agents.length;
  const agent = await proxy.createRouteDispatcher(new Map(), { allowH2: false });
  assert.equal(agents.length, count + 1);
  assert.equal(agent.options.allowH2, false);
  assert.equal(f.created.length, 0);
  await agent.close();
});
