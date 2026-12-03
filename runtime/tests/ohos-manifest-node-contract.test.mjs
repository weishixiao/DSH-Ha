import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

const validator = fileURLToPath(new URL('../ohos/package/validate-manifest.mjs', import.meta.url));
const core = fileURLToPath(new URL('../../app/ohos/entry/src/main/ets/runtime/RuntimeCore.ets', import.meta.url));
const required = [
  'node_modules/@deepseek-ai/dsh/lib/bin.js',
  'runtime/ohos/preload.mjs',
  'runtime/ohos/process/index.mjs',
  'runtime/ohos/process/sandbox.mjs',
  'runtime/ohos/lifecycle/index.mjs',
  'runtime/ohos/phone/index.mjs',
  'runtime/ohos/capabilities/index.mjs',
  'runtime/bridge/dsh-go-bridge/lib/index.js',
  'runtime/ohos/process/child-process.mjs',
];

// Run with the official 24.22.3 binary; never spoof process.version.
test('manifest validator uses an explicit exact host contract and the actual P2 consumer', {
  skip: process.version !== 'v24.22.3' ? 'Requires the official Node 24.22.3 runtime' : false,
}, async (t) => {
  const directory = mkdtempSync(join(tmpdir(), 'manifest-node-contract-'));
  t.after(() => rmSync(directory, { recursive: true, force: true }));
  const manifestPath = join(directory, 'manifest.json');
  const manifest = {
    schema: 1, runtimeVersion: 'ohos-validator-fixture', dshVersion: '0.0.0-fixture',
    nodeVersion: '24.22.3',
    files: required.map(path => ({ path, size: 0, sha256: '0'.repeat(64) })),
  };
  writeFileSync(manifestPath, JSON.stringify(manifest));
  const run = (...version) => {
    const result = spawnSync(process.execPath, [validator, core, manifestPath, ...version], {
      encoding: 'utf8', timeout: 30_000,
    });
    assert.ifError(result.error);
    return result;
  };

  await t.test('explicit 24.22.3 succeeds with a valid P2 manifest', () => {
    const result = run('24.22.3');
    assert.equal(result.status, 0, result.stderr);
    const report = JSON.parse(result.stdout);
    assert.equal(report.status, 'PASS');
    assert.equal(report.runtimeVersion, manifest.runtimeVersion);
    assert.equal(report.files, required.length);
    assert.equal(report.sourceSha256, createHash('sha256').update(readFileSync(core)).digest('hex'));
  });

  await t.test('explicit 24.22.1 rejects the actual 24.22.3 host', () => {
    const result = run('24.22.1');
    assert.equal(result.status, 1);
    assert.match(result.stderr, /Manifest validation requires Node 24\.22\.1/);
    assert.equal(result.stdout, '');
  });

  await t.test('omitting the version preserves the old 24.22.1 default', () => {
    const result = run();
    assert.equal(result.status, 1);
    assert.match(result.stderr, /Manifest validation requires Node 24\.22\.1/);
    assert.equal(result.stdout, '');
  });

  await t.test('malformed explicit versions fail before manifest validation', () => {
    for (const version of ['', '24.22', 'v24.22.3', '24.22.3-suffix', '24.22.3\n']) {
      const result = run(version);
      assert.equal(result.status, 1, JSON.stringify(version));
      assert.match(result.stderr, /Invalid Node version/);
      assert.equal(result.stdout, '');
    }
  });

  await t.test('the actual P2 consumer still rejects a missing fixed entry', () => {
    writeFileSync(manifestPath, JSON.stringify({ ...manifest, files: manifest.files.slice(1) }));
    const result = run('24.22.3');
    assert.equal(result.status, 1);
    assert.match(result.stderr, /ohos_manifest_invalid/);
    assert.equal(result.stdout, '');
  });

  await t.test('the actual P2 consumer checks the explicit manifest version', () => {
    writeFileSync(manifestPath, JSON.stringify({ ...manifest, nodeVersion: '24.22.1' }));
    const result = run('24.22.3');
    assert.equal(result.status, 1);
    assert.match(result.stderr, /ohos_manifest_invalid/);
    assert.equal(result.stdout, '');
  });

  const source = readFileSync(core, 'utf8');
  const code = stripTypeScriptTypes(source, { mode: 'strip' });
  const { validateManifest } = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
  await t.test('P2 defaults remain 24.22.1 and explicit contracts are exact', () => {
    assert.throws(() => validateManifest(manifest), { code: 'ohos_manifest_invalid' });
    assert.throws(() => validateManifest(manifest, '24.22.1'), { code: 'ohos_manifest_invalid' });
    assert.equal(validateManifest(manifest, '24.22.3'), manifest);
    const legacy = { ...manifest, nodeVersion: '24.22.1' };
    assert.equal(validateManifest(legacy), legacy);
  });

  await t.test('explicit contracts preserve P2 checksum field validation', () => {
    writeFileSync(manifestPath, JSON.stringify({ ...manifest, files: manifest.files.map((file, index) =>
      index === 0 ? { ...file, sha256: 'invalid' } : file) }));
    const result = run('24.22.3');
    assert.equal(result.status, 1);
    assert.match(result.stderr, /ohos_manifest_invalid/);
    assert.equal(result.stdout, '');
  });

  await t.test('explicit host and manifest contracts preserve P2 path validation', () => {
    writeFileSync(manifestPath, JSON.stringify({ ...manifest, files: [
      ...manifest.files, { path: '../escape.mjs', size: 0, sha256: '0'.repeat(64) },
    ] }));
    const result = run('24.22.3');
    assert.equal(result.status, 1);
    assert.match(result.stderr, /ohos_manifest_invalid/);
    assert.equal(result.stdout, '');
  });
});
