// Actual WebServer entry and HTTP pipeline; fixtures own only resource inputs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter, once } from 'node:events';
import { createReadStream } from 'node:fs';
import { mkdir, writeFile, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { get, request } from 'node:http';
import { connect } from 'node:net';
import { Readable } from 'node:stream';
const moduleUrl = process.env.REVIEWED_WEBSERVER_MODULE;
const work = process.env.REVIEWED_WEBSERVER_WORK;
assert(moduleUrl && work, 'validator module/work inputs required');
const { WebServer } = await import(moduleUrl);
const { Context } = await import(new URL('../../cordis/lib/index.js', moduleUrl).href);
const bytes = Buffer.from('reviewed resource fixture\0中文\n');
async function bounded(promise, label) {
  let timer;
  try { return await Promise.race([promise, new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(label)), 3000);
  })]); } finally { clearTimeout(timer); }
}
function closed(stream) { return stream.closed ? Promise.resolve() : new Promise(resolve => stream.once('close', resolve)); }

async function fixture(t, label) {
  const root = join(work, 'assets-' + label);
  await mkdir(root, { recursive: true });
  const small = join(root, 'small.bin'), large = join(root, 'large.bin');
  await writeFile(small, bytes);
  await writeFile(large, Buffer.alloc(16 * 1024 * 1024, 0x61));
  const ctx = new Context(), streams = [], sockets = new Set(), pending = new Set();
  // The registered route-guard predecessor waits for connection, then promotes
  // named-route policy to required. Supply its actual fixture inputs; never
  // replace dshGoRouteRejection/authorize or mark this route as globally open.
  const peerLifetime = new AbortController();
  ctx.provide('connection', {});
  ctx.on('webserver/authorize', (_request, policy) => policy === 'deny'
    ? { kind: 'deny', status: 403 }
    : { kind: 'allow', peer: { signal: peerLifetime.signal } });
  t.after(() => peerLifetime.abort());
  let resources = 0, entries = 0;
  const originalServe = WebServer.prototype.serveResource;
  t.mock.method(WebServer.prototype, 'serveResource', function (...args) {
    entries++;
    const done = originalServe.apply(this, args);
    pending.add(done);
    done.finally(() => pending.delete(done)).catch(() => {});
    return done;
  });
  t.after(async () => {
    // Emergency cleanup occurs only after the test's production-close assertions.
    for (const socket of sockets) socket.destroy();
    for (const stream of streams) stream.destroy();
    try {
      await ctx.fiber.dispose();
      await bounded(Promise.allSettled([...pending]), 'HTTP exchanges did not settle in cleanup');
      await Promise.all(streams.map(closed));
    } finally { await rm(root, { recursive: true, force: true }); }
  });
  await ctx.plugin(WebServer, { host: '127.0.0.1', port: 0, compression: 'none' }).await();
  const web = ctx.webServer;
  web.server.on('connection', socket => { sockets.add(socket); socket.once('close', () => sockets.delete(socket)); });
  ctx.effect(() => web.register({ kind: 'prefix', path: '/fixture', auth: 'required', resource: req => {
    resources++;
    const headers = { 'content-type': 'application/octet-stream' };
    if (req.method === 'HEAD') return new Response(null, { status: 200, headers });
    const file = new URL(req.url).pathname.endsWith('/large') ? large : small;
    const stream = createReadStream(file, { highWaterMark: 4096 });
    stream.on('error', () => {}); // Readable.toWeb cancellation may surface AbortError.
    streams.push(stream);
    return new Response(Readable.toWeb(stream), { status: 200, headers });
  } }));
  return { ctx, web, streams, pending, resources: () => resources, entries: () => entries,
    async raw(path) {
      const arrived = once(web.server, 'request');
      const socket = connect(web.port, '127.0.0.1');
      socket.on('error', () => {});
      await once(socket, 'connect');
      socket.write(`GET /fixture/${path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n`);
      const [req, res] = await arrived;
      return { socket, req, res };
    },
    async read(method) {
      return await new Promise((resolve, reject) => {
        const req = request({ host: '127.0.0.1', port: web.port, path: '/fixture/small', method, agent: false }, res => {
          const chunks = [];
          res.on('data', chunk => chunks.push(chunk));
          res.once('error', reject);
          res.once('end', () => resolve({ status: res.statusCode, type: res.headers['content-type'], body: Buffer.concat(chunks) }));
        });
        req.once('error', reject); req.end();
      });
    } };
}

test('serveResource entry skips independently aborted request/response/signal', { timeout: 5000 }, async () => {
  const observations = [];
  for (const kind of ['request', 'response', 'signal']) {
    const controller = new AbortController();
    if (kind === 'signal') controller.abort();
    const req = { method: 'GET', headers: {}, aborted: kind === 'request' };
    const res = new EventEmitter();
    res.destroyed = kind === 'response';
    let writes = 0, ends = 0, calls = 0;
    res.writeHead = () => { writes++; };
    res.end = () => { ends++; };
    await WebServer.prototype.serveResource.call({}, req, res, new URL('http://fixture.invalid/'),
      () => { calls++; return new Response(null); }, controller.signal, undefined);
    observations.push({ kind, calls, writes, ends });
  }
  assert.deepEqual(observations, ['request', 'response', 'signal'].map(kind => ({ kind, calls: 0, writes: 0, ends: 0 })));
});

test('real HTTP GET retains exact bytes and HEAD opens no extra source', { timeout: 8000 }, async t => {
  const f = await fixture(t, 'get-head');
  const got = await bounded(f.read('GET'), 'GET did not finish');
  assert.equal(got.status, 200); assert.equal(got.type, 'application/octet-stream');
  assert.deepEqual(got.body, bytes);
  assert.equal(f.streams.length, 1);
  await bounded(closed(f.streams[0]), 'GET source did not close');
  const head = await bounded(f.read('HEAD'), 'HEAD did not finish');
  assert.equal(head.status, 200); assert.equal(head.type, got.type); assert.equal(head.body.length, 0);
  assert.equal(f.streams.length, 1);
  assert.equal(f.resources(), 2); assert.equal(f.entries(), 2);
});

test('real live peer abort closes its opened source through production cancellation', { timeout: 8000 }, async t => {
  const f = await fixture(t, 'live-abort');
  const { socket, res } = await f.raw('large');
  await bounded(once(socket, 'data'), 'live response delivered no bytes');
  assert.equal(f.streams.length, 1, 'resource really opened before disconnect');
  const source = f.streams[0];
  assert.equal(source.closed, false);
  const sourceClosed = closed(source), responseClosed = once(res, 'close');
  socket.destroy(); // The client disconnect is the trigger; never destroy the source here.
  await bounded(responseClosed, 'server did not observe client close');
  await bounded(sourceClosed, 'production abort failed to close source');
  await bounded(Promise.all([...f.pending]), 'production exchange failed to settle');
  assert.equal(source.destroyed, true); assert.equal(source.closed, true);
  assert.equal(f.entries(), 1); assert.equal(f.resources(), 1);
});

test('route barrier released after real disconnect never enters resource serving', { timeout: 8000 }, async t => {
  const f = await fixture(t, 'route-barrier');
  const gate = Promise.withResolvers(), entered = Promise.withResolvers(), finished = Promise.withResolvers();
  const detach = f.ctx.on('webserver/request', async (_req, _res, next) => {
    entered.resolve();
    await gate.promise;
    try { await next(); } finally { finished.resolve(); }
  });
  t.after(() => { gate.resolve(); detach(); });
  const { socket, res } = await f.raw('small');
  await bounded(entered.promise, 'request never reached route barrier');
  const responseClosed = once(res, 'close'); socket.destroy();
  await bounded(responseClosed, 'server failed to observe gated disconnect');
  gate.resolve();
  await bounded(finished.promise, 'released route barrier did not complete');
  assert.equal(f.entries(), 0, 'upstream handle socket gate skips serveResource');
  assert.equal(f.resources(), 0); assert.equal(f.streams.length, 0);
});
