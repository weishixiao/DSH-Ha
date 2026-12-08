// Actual SDK public StdioClientTransport. Only process/stream peer is controlled.
import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import { pathToFileURL } from 'node:url';
import { join } from 'node:path';
const format = process.env.REVIEWED_OH_MCP_FORMAT;
assert(['esm', 'cjs'].includes(format));
const { StdioClientTransport } = await import(pathToFileURL(join(process.env.DSH_PREFIX,
  'node_modules/@modelcontextprotocol/client/dist', format === 'cjs' ? 'stdio.cjs' : 'stdio.mjs')));
function fixture() {
  let callback, spawns = 0;
  const child = new EventEmitter();
  child.stdout = new PassThrough(); child.stderr = new PassThrough(); child.stdin = new EventEmitter();
  child.stdin.destroyed = false;
  child.stdin.write = (_data, cb) => { callback = cb; return false; };
  child.stdin.end = () => {};
  child.pid = undefined; child.exitCode = 0; child.signalCode = null;
  child.kill = () => { child.emit('close', 0); return true; };
  const transport = new StdioClientTransport({ command: 'synthetic-no-native-spawn', spawn() {
    spawns++; queueMicrotask(() => child.emit('spawn')); return child;
  } });
  return { transport, child, written: () => callback?.(), spawns: () => spawns };
}
const turn = () => new Promise(resolve => setImmediate(resolve));
test('SDK spawn override starts public transport and pending send waits for callback plus drain', async () => {
  // Both orderings independently prove AND semantics; neither alone suffices.
  for (const first of ['drain', 'callback']) {
    const f = fixture(); await f.transport.start(); assert.equal(f.spawns(), 1);
    let settled = false;
    const pending = f.transport.send({ jsonrpc: '2.0', method: 'fixture' }).then(() => { settled = true; });
    if (first === 'drain') f.child.stdin.emit('drain'); else f.written();
    await turn(); assert.equal(Number(settled), 0, `send must wait after ${first} alone`);
    if (first === 'drain') f.written(); else f.child.stdin.emit('drain');
    await pending; assert.equal(Number(settled), 1); await f.transport.close();
  }
});
test('SDK process close rejects pending public send and removes listeners', async () => {
  const f = fixture(); await f.transport.start();
  let rejection;
  // Attach both handlers immediately; a deliberately broken implementation may
  // remain pending, but its failure is a finite assertion rather than a timeout.
  const pending = f.transport.send({ jsonrpc: '2.0', method: 'fixture' }).then(
    () => { rejection = 'unexpected fulfillment'; }, error => { rejection = error; });
  f.child.emit('close', 0); await turn();
  assert.equal(Number(rejection instanceof Error), 1, 'process close must reject pending send');
  assert.match(rejection.message, /Stdio transport closed/); await pending;
  assert.equal(f.child.stdin.listenerCount('drain'), 0);
});
test('SDK public close rejects pending send before transport cleanup', async () => {
  const f = fixture(); await f.transport.start();
  let rejection;
  const pending = f.transport.send({ jsonrpc: '2.0', method: 'fixture' }).then(
    () => { rejection = 'unexpected fulfillment'; }, error => { rejection = error; });
  await f.transport.close(); await turn();
  assert.equal(Number(rejection instanceof Error), 1, 'public close must reject pending send');
  assert.match(rejection.message, /Stdio transport closed/); await pending;
  assert.equal(f.child.stdin.listenerCount('drain'), 0);
});
