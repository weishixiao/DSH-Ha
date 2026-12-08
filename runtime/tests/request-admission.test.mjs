import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { requestRejection } from '../bridge/dsh-go-bridge/lib/request-admission.js';
import { registerLifecycleRoutes } from '../ohos/lifecycle/index.mjs';
import { apply as registerCapabilities } from '../ohos/capabilities/index.mjs';
import { readFile } from 'node:fs/promises';
const phoneUrl = new URL('../ohos/phone/routes.mjs', import.meta.url);
// This GET-only admission regression never invokes the phone queue. Model only
// its error class so this dependency-free suite needs no installed DSH prefix.
const phoneSource = (await readFile(phoneUrl, 'utf8'))
  .replace("import { PhoneProtocolError } from './queue.mjs';", 'class PhoneProtocolError extends Error {}')
  .replace("'../../bridge/dsh-go-bridge/lib/request-admission.js'", JSON.stringify(new URL('../bridge/dsh-go-bridge/lib/request-admission.js', import.meta.url).href));
const { registerPhoneRoutes } = await import('data:text/javascript;base64,' + Buffer.from(phoneSource).toString('base64'));
const linuxUrl = new URL('../ohos/linux/control.mjs', import.meta.url);
// GET admission does not construct or invoke a Linux job proxy.
const linuxSource = (await readFile(linuxUrl, 'utf8'))
  .replace("import { LinuxProxyPolicy, withoutInheritedProxy } from './proxy.mjs';", 'const LinuxProxyPolicy = undefined, withoutInheritedProxy = undefined;')
  .replace(/from '([^']+)'/g, (line, specifier) => specifier.startsWith('.')
    ? 'from ' + JSON.stringify(new URL(specifier, linuxUrl).href) : line);
const { registerLinuxControlRoutes } = await import('data:text/javascript;base64,' + Buffer.from(linuxSource).toString('base64'));

function exchange(url = '/control?query=1') {
  const req = Object.assign(new EventEmitter(), {
    headers: { host: 'localhost', authorization: 'Bearer fixture' },
    method: 'GET', url, socket: { destroyed: false },
  });
  const res = Object.assign(new EventEmitter(), {
    destroyed: false,
    writeHead(status, headers) { this.status = status; this.headers = headers; },
    end(body) { this.body = body; this.emit('finish'); },
  });
  return { req, res };
}
const peer = () => ({ signal: new AbortController().signal });
const context = authorize => ({ get: name => name === 'connection' ? {} : undefined, webServer: { authorize } });
function assertDetached(req, res) {
  assert.equal(req.listenerCount('aborted'), 0);
  assert.equal(res.listenerCount('close'), 0);
  assert.equal(res.listenerCount('finish'), 0);
}

test('legacy method preserves allow and all rejection statuses with original request and receiver', () => {
  for (const status of [undefined, 400, 401, 403, 429, 500, 503]) {
    const { req, res } = exchange();
    const connection = { requestRejection(actual) {
      assert.equal(this, connection); assert.equal(actual, req); return status;
    } };
    const ctx = { get: () => connection, webServer: { authorize() { assert.fail('legacy takes precedence'); } } };
    assert.equal(requestRejection(ctx, req, res), status);
    assertDetached(req, res);
  }
});

test('alpha2 sends the complete structured request to required admission', () => {
  const { req, res } = exchange();
  let captured;
  const ctx = context(function (request, policy) {
    assert.equal(this, ctx.webServer); assert.equal(policy, 'required'); captured = request;
    return { kind: 'allow', peer: peer() };
  });
  assert.equal(requestRejection(ctx, req, res), undefined);
  assert.equal(captured.headers, req.headers); assert.equal(captured.method, req.method);
  assert.equal(captured.socket, req.socket); assert.equal(captured.transport, 'http');
  assert(captured.url instanceof URL); assert.equal(captured.url.href, 'http://x/control?query=1');
  assert(captured.signal instanceof AbortSignal); assert.equal(captured.signal.aborted, false);
  res.emit('finish'); assertDetached(req, res);
  res.emit('close'); assert.equal(captured.signal.aborted, false);
});

for (const status of [401, 403, 503]) test(`alpha2 preserves deny ${status} and releases listeners`, () => {
  const { req, res } = exchange();
  assert.equal(requestRejection(context(() => ({ kind: 'deny', status })), req, res), status);
  assertDetached(req, res);
});

test('missing service or admission API fails closed', () => {
  for (const ctx of [
    { get: () => undefined },
    { get: () => undefined, webServer: { authorize() { assert.fail('connection is not ready'); } } },
    { get: () => ({}) },
    { get: () => ({}), webServer: {} },
  ]) {
    const { req, res } = exchange();
    assert.equal(requestRejection(ctx, req, res), 503); assertDetached(req, res);
  }
});

test('invalid or peer-less results fail closed rather than treating undefined as allow', () => {
  for (const result of [undefined, null, false, 401, {}, { kind: 'allow' },
    { kind: 'allow', peer: {} }, { kind: 'allow', peer: { signal: { aborted: false } } },
    { kind: 'deny', status: 200 }, { kind: 'deny', status: '401' },
    { kind: 'unknown', peer: peer() }, Promise.resolve({ kind: 'allow', peer: peer() }),
  ]) {
    const { req, res } = exchange();
    assert.equal(requestRejection(context(() => result), req, res), 503); assertDetached(req, res);
  }
});

test('revoked Peer is denied even if an incomplete provider returns allow', () => {
  const { req, res } = exchange();
  assert.equal(requestRejection(context(() => ({ kind: 'allow', peer: { signal: AbortSignal.abort() } })), req, res), 401);
  assertDetached(req, res);
});

test('invalid inputs and throwing authorization fail closed without leaking listeners', () => {
  for (const change of [
    req => { req.url = 'http://['; }, req => { req.headers = null; },
    req => { req.method = null; }, req => { req.socket = null; },
    req => { req.url = {}; }, req => { req.once = undefined; },
    req => { req.headers = []; }, req => { req.socket = 42; },
  ]) {
    const { req, res } = exchange(); change(req);
    assert.equal(requestRejection(context(() => { assert.fail('invalid request reached authorization'); }), req, res), 503);
    assertDetached(req, res);
  }
  const { req, res } = exchange();
  assert.equal(requestRejection(context(() => { throw new TypeError('provider unavailable'); }), req, res), 503);
  assertDetached(req, res);
});

for (const event of ['aborted', 'close', 'finish']) test(`request signal has bounded listeners for ${event}`, () => {
  const { req, res } = exchange(); let signal;
  const ctx = context(request => { signal = request.signal; return { kind: 'allow', peer: peer() }; });
  assert.equal(requestRejection(ctx, req, res), undefined);
  (event === 'aborted' ? req : res).emit(event);
  assert.equal(signal.aborted, event !== 'finish'); assertDetached(req, res);
});

test('already disconnected exchanges never reach authorization', () => {
  for (const disconnect of [
    ({ req }) => { req.aborted = true; },
    ({ req }) => { req.socket.destroyed = true; },
    ({ res }) => { res.destroyed = true; },
  ]) {
    const f = exchange(); disconnect(f);
    assert.equal(requestRejection(context(() => { assert.fail('disconnected'); }), f.req, f.res), 503);
    assertDetached(f.req, f.res);
  }
});

test('upgrade passes its actual transport and socket lifecycle', () => {
  const { req } = exchange('/stream'), socket = new EventEmitter(); let captured;
  const ctx = context(request => { captured = request; return { kind: 'allow', peer: peer() }; });
  assert.equal(requestRejection(ctx, req, socket, 'upgrade'), undefined);
  assert.equal(captured.transport, 'upgrade'); assert.equal(captured.socket, req.socket);
  socket.emit('close'); assert.equal(captured.signal.aborted, true); assertDetached(req, socket);
});

for (const mode of ['legacy', 'alpha2']) test(`all four shared route inputs execute with ${mode} admission`, async () => {
  const routes = new Map(); let rejected, checks = 0;
  const connection = mode === 'legacy' ? { requestRejection() { checks++; return rejected; } } : {};
  const ctx = {
    get: name => name === 'connection' ? connection : undefined,
    inject(_deps, fn) { fn(ctx); }, effect(fn) { fn(); },
    webServer: {
      register(route) { routes.set(route.path, route.handler); },
      authorize(_request, policy) {
        checks++; assert.equal(policy, 'required');
        return rejected === undefined ? { kind: 'allow', peer: peer() } : { kind: 'deny', status: rejected };
      },
    },
  };
  registerLifecycleRoutes(ctx, { status: () => ({ v: 1 }) }, { status: () => ({}) });
  registerPhoneRoutes(ctx, {}); registerLinuxControlRoutes(ctx, { status: () => ({}) });
  const symbol = Symbol.for('dsh.go.ohos.sim'), prior = globalThis[symbol];
  try { globalThis[symbol] = true; registerCapabilities(ctx); }
  finally { if (prior === undefined) delete globalThis[symbol]; else globalThis[symbol] = prior; }
  for (const [url, success] of [
    ['/dsh-go/v1/lifecycle', 200], ['/dsh-go/v1/runtime-capabilities', 200],
    ['/dsh-go/v1/phone/next', 405], ['/dsh-go/v1/linux', 200],
  ]) {
    const handler = routes.get(url); assert.equal(typeof handler, 'function');
    for (const status of [undefined, 401, 403, 503]) {
      rejected = status; const { req, res } = exchange(url);
      await handler(req, res); assert.equal(res.status, status ?? success, url);
      assertDetached(req, res);
    }
  }
  assert.equal(checks, 16);
});
