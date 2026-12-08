// Actual Sandbox/Local public methods; OH global seam is a test boundary only.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile, readFile, rm } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
const prefix = process.env.DSH_PREFIX;
const work = resolve(process.env.REVIEWED_SANDBOX_WORK);
const load = name => import(pathToFileURL(join(prefix, 'node_modules/@deepseek-ai', name, 'lib/index.js')));
const { Context } = await load('cordis');
const scopes = [];
let active;
const seam = {
  workspaceEditScope(target, policy, signal) {
    scopes.push({ kind: 'edit', target, policy, signal });
    return async operation => operation(active);
  },
  workspaceMoveScope(source, destination, policy, signal) {
    scopes.push({ kind: 'move', source, destination, policy, signal });
    return async operation => operation({ source: active, destination: active, beginCommit() {} });
  },
};
const symbol = Symbol.for('dsh.go.ohos.workspace-edit');
const platformDescriptor = Object.getOwnPropertyDescriptor(process, 'platform');
const seamDescriptor = Object.getOwnPropertyDescriptor(globalThis, symbol);
let SandboxedFileSystem;
try {
  Object.defineProperty(process, 'platform', { value: 'openharmony', configurable: true });
  Object.defineProperty(globalThis, symbol, { value: seam, configurable: true });
  ({ SandboxedFileSystem } = await load('dsh-fs-sandbox'));
} finally {
  Object.defineProperty(process, 'platform', platformDescriptor);
  if (seamDescriptor) Object.defineProperty(globalThis, symbol, seamDescriptor);
  else delete globalThis[symbol];
}
function io() {
  let data = 'alpha\r\n', version = 'v1', count = 0;
  return {
    probe: async () => { count++; return { type: 'file', version, mode: 420, size: Buffer.byteLength(data) }; },
    read: async () => { count++; return Buffer.from(data); },
    openDiffInput: async () => {
      count++; const bytes = Buffer.from(data); let at = 0;
      return { stat: async () => ({ isFile: () => true, size: BigInt(bytes.length) }),
        read: async (buffer, offset, length) => {
          const n = Math.min(length, bytes.length - at); bytes.copy(buffer, offset, at, at + n); at += n;
          return { bytesRead: n };
        }, close: async () => {} };
    },
    write: async text => { count++; data = text; version = 'v2'; },
    writeWhole: async text => { count++; data = text; version = 'v2'; },
    remove: async () => { count++; data = ''; },
    count: () => count,
  };
}
async function fixture(t, policy) {
  const root = await mkdtemp(join(work, 'sandbox-'));
  const ctx = new Context();
  t.after(async () => { try { await ctx.fiber.dispose(); } finally { await rm(root, { recursive: true, force: true }); } });
  let resolved = 0;
  ctx.provide('sandboxPolicy', { defaultMode: policy.mode, resolve() { resolved++; return policy; } });
  await ctx.plugin(SandboxedFileSystem, { cwd: root }).await();
  assert.ok(ctx.fs instanceof SandboxedFileSystem);
  // The write-bypass negative really reaches LocalFileSystem ordinary write.
  // A present absolute file and internals.platform='linux' avoid Windows native
  // DACL dependencies; this is only a publication peer for that negative path.
  ctx.fs.internals.platform = 'linux';
  const path = join(root, 'one.txt'), destination = join(root, 'two.txt');
  await writeFile(path, 'alpha\r\n'); await writeFile(destination, 'alpha\r\n');
  return { fs: ctx.fs, resolved: () => resolved,
    target: { targetKey: path, displayPath: path }, dest: { targetKey: destination, displayPath: destination },
    readActual: () => readFile(path, 'utf8') };
}
function invoke(f, name, signal) {
  if (name === 'write') return f.fs.writeText(f.target, 'beta\r\n', undefined, signal);
  if (name === 'edit') return f.fs.editText(f.target, { oldString: 'alpha', newString: 'beta' }, undefined, signal);
  if (name === 'patch') return f.fs.patchText(f.target, [{ lineNumber: 1, oldLines: ['alpha'], newLines: ['beta'], isEndOfFile: false }], undefined, signal);
  if (name === 'delete') return f.fs.deleteFile(f.target, undefined, signal);
  return f.fs.moveFile(f.target, f.dest, {}, signal);
}
test('actual SandboxedFileSystem captures one policy per call and invokes all five real transaction consumers', async t => {
  const policy = { mode: 'danger-full-access' }, f = await fixture(t, policy);
  const signal = new AbortController().signal;
  for (const name of ['write', 'edit', 'patch', 'delete', 'move']) {
    active = io(); const before = f.resolved(), n = scopes.length;
    await invoke(f, name, signal);
    if (name === 'write' && scopes.length === n) {
      // A broken delegate must have completed real local IO, not failed ENOENT.
      assert.equal(await f.readActual(), 'beta\r\n', 'negative ordinary publication completed');
    }
    assert.equal(f.resolved() - before, 1, name + ' resolves policy once');
    assert.equal(scopes.length - n, 1, name + ' creates one scope');
    const seen = scopes.at(-1);
    assert.equal(seen.policy, policy); assert.equal(seen.signal, signal);
    assert.equal(seen.kind, name === 'move' ? 'move' : 'edit');
    if (name === 'move') { assert.equal(seen.source, f.target); assert.equal(seen.destination, f.dest); }
    else assert.equal(seen.target, f.target);
    assert.ok(active.count() > 0, name + ' actually consumes IO');
    assert.equal(f.fs.locks.size, 0);
  }
});
test('actual checkedTarget read-only refusal stops all five scopes before local IO', async t => {
  const f = await fixture(t, { mode: 'read-only' });
  const bytes = await f.readActual();
  for (const name of ['write', 'edit', 'patch', 'delete', 'move']) {
    active = io(); const n = scopes.length, before = f.resolved();
    await assert.rejects(invoke(f, name), error => error.code === 'FS_SANDBOX_DENIED');
    assert.equal(f.resolved() - before, 1); assert.equal(scopes.length, n);
    assert.equal(active.count(), 0); assert.equal(f.fs.locks.size, 0);
    assert.equal(await f.readActual(), bytes);
  }
});
