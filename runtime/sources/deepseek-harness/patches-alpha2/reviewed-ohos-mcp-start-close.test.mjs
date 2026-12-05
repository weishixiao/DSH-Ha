// Real staged StdioClientTransport; only the external process boundary is replaced.
import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { registerHooks } from 'node:module';

const moduleUrl = process.env.REVIEWED_OHOS_MODULE;
assert(moduleUrl, 'REVIEWED_OHOS_MODULE is required');
function fakeSpawn() {
  const child = new EventEmitter();
  child.stdin = new EventEmitter();
  child.stdout = new EventEmitter();
  child.stderr = new EventEmitter();
  return child;
}
// A CommonJS boundary stub works for require() and ESM default import alike.
const fakeUrl = new URL('./.reviewed-cross-spawn.cjs', import.meta.url).href;
const hook = registerHooks({
  resolve(specifier, context, next) {
    return specifier === 'cross-spawn' ? { url: fakeUrl, shortCircuit: true } : next(specifier, context);
  },
  load(url, context, next) {
    return url === fakeUrl ? { format: 'commonjs', shortCircuit: true,
      source: 'module.exports = () => globalThis.__REVIEWED_MCP_CHILD__;' } : next(url, context);
  },
});
const { StdioClientTransport } = await import(moduleUrl);
test.after(() => { hook.deregister(); delete globalThis.__REVIEWED_MCP_CHILD__; });

test('close before spawn/error rejects startup with CONNECTION_CLOSED', { timeout: 2000 }, async () => {
  const child = fakeSpawn();
  globalThis.__REVIEWED_MCP_CHILD__ = child;
  const transport = new StdioClientTransport({ command: 'fixture-never-executed', args: [], env: {} });
  const pending = transport.start();
  setImmediate(() => child.emit('close', null));
  await assert.rejects(pending, error => {
    assert.match(error.message, /closed before startup/i);
    assert.equal(error.code, 'CONNECTION_CLOSED');
    return true;
  });
  assert.equal(transport._process, undefined);
});

test('settled startup retains onclose on later close', { timeout: 2000 }, async () => {
  const child = fakeSpawn();
  globalThis.__REVIEWED_MCP_CHILD__ = child;
  const transport = new StdioClientTransport({ command: 'fixture-never-executed', args: [], env: {} });
  const pending = transport.start();
  child.emit('spawn');
  await pending;
  let closed = 0;
  transport.onclose = () => { closed++; };
  child.emit('close', 0);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(closed, 1);
  assert.equal(transport._process, undefined);
});
