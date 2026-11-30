// Actual staged workspace module; the validator exposes only its private helper in memory.
import test from 'node:test';
import assert from 'node:assert/strict';
const moduleUrl = process.env.REVIEWED_OHOS_MODULE;
assert(moduleUrl, 'REVIEWED_OHOS_MODULE is required');
const { workspaceTemporaryRoot } = await import(moduleUrl);

test('native OH uses its private temporaryRoot; non-OH retains the OS temporary root', () => {
  const platform = Object.getOwnPropertyDescriptor(process, 'platform');
  const key = Symbol.for('dsh.go.ohos.sim');
  const marker = Object.getOwnPropertyDescriptor(globalThis, key);
  try {
    delete globalThis[key];
    for (const value of ['linux', 'android']) {
      Object.defineProperty(process, 'platform', { ...platform, value });
      assert.equal(typeof workspaceTemporaryRoot({ subprocess: {} }), 'string');
    }
    Object.defineProperty(process, 'platform', { ...platform, value: 'openharmony' });
    assert.throws(() => workspaceTemporaryRoot({ subprocess: {} }), /private temporaryRoot/);
    assert.equal(workspaceTemporaryRoot({ subprocess: { temporaryRoot: '/private/granted' } }), '/private/granted');
  } finally {
    Object.defineProperty(process, 'platform', platform);
    if (marker) Object.defineProperty(globalThis, key, marker); else delete globalThis[key];
  }
});

test('OH simulation uses the private root and rejects relative/missing roots', () => {
  const key = Symbol.for('dsh.go.ohos.sim');
  const marker = Object.getOwnPropertyDescriptor(globalThis, key);
  globalThis[key] = true;
  try {
    assert.equal(workspaceTemporaryRoot({ subprocess: { temporaryRoot: '/sim/granted' } }), '/sim/granted');
    assert.throws(() => workspaceTemporaryRoot({ subprocess: { temporaryRoot: 'relative/granted' } }), /private temporaryRoot/);
    assert.throws(() => workspaceTemporaryRoot({ subprocess: {} }), /private temporaryRoot/);
  } finally {
    if (marker) Object.defineProperty(globalThis, key, marker); else delete globalThis[key];
  }
});
