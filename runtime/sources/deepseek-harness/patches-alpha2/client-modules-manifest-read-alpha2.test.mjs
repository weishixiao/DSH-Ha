// Exact alpha.2 registry methods, without installing or changing its lock prefix.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {mkdtemp, mkdir, rm, writeFile} from 'node:fs/promises';
import {createRequire, syncBuiltinESMExports} from 'node:module';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {pathToFileURL} from 'node:url';

assert(process.env.DSH_PREFIX && process.env.CLIENT_MODULES_MODULE,
  'Set DSH_PREFIX and CLIENT_MODULES_MODULE to the lock prefix and candidate');
const prefix = process.env.DSH_PREFIX;
const originalModule = join(prefix, 'node_modules/@deepseek-ai/dsh-client-modules/lib/index.js');
const require = createRequire(originalModule);
const source = fs.readFileSync(process.env.CLIENT_MODULES_MODULE, 'utf8')
  .replace(/^import (.+) from "([^"]+)";$/gm, (line, names, name) =>
    name.startsWith('node:') ? line : `import ${names} from ${JSON.stringify(pathToFileURL(require.resolve(name)).href)};`)
  .replaceAll('import.meta.url', JSON.stringify(pathToFileURL(originalModule).href));
const {ClientModuleRegistry} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const manifest = immediately => JSON.stringify({name: 'client-fixture', exports: {'./client': './client.js'},
  dsh: {client: {platform: 'web', immediately}}});

function registry(moduleUrl) {
  const value = Object.create(ClientModuleRegistry.prototype);
  Object.defineProperty(value, 'ctx', {value: {loader: {internal: {
    version: 'v2', resolveSync: () => ({url: moduleUrl}),
  }}}});
  return value;
}

test('one metadata lookup uses the first manifest snapshot and the next lookup sees replacement', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'alpha2-manifest-'));
  t.after(() => rm(dir, {recursive: true, force: true}));
  const filename = join(dir, 'package.json');
  const moduleUrl = pathToFileURL(join(dir, 'client.js')).href;
  await writeFile(filename, manifest(false));
  await writeFile(join(dir, 'client.js'), 'void 0;');
  const originalRead = fs.readFileSync;
  let reads = 0;
  const hook = t.mock.method(fs, 'readFileSync', function(path, ...args) {
    const bytes = originalRead.call(this, path, ...args);
    if (path === filename && ++reads === 1) fs.writeFileSync(filename, manifest(true));
    return bytes;
  });
  syncBuiltinESMExports();
  t.after(() => {hook.mock.restore(); syncBuiltinESMExports();});
  const subject = registry(moduleUrl);
  const first = subject.resolveMeta(moduleUrl, pathToFileURL(dir + '/').href);
  assert.equal(first.meta.immediately, false); assert.equal(reads, 1);
  const second = subject.resolveMeta(moduleUrl, pathToFileURL(dir + '/').href);
  assert.equal(second.meta.immediately, true); assert.equal(reads, 2);
});

test('malformed nearer manifest is still skipped in favor of the matching ancestor', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'alpha2-manifest-parent-'));
  t.after(() => rm(dir, {recursive: true, force: true}));
  const child = join(dir, 'child'); await mkdir(child);
  await writeFile(join(dir, 'package.json'), manifest(false));
  await writeFile(join(child, 'package.json'), '{');
  const moduleUrl = pathToFileURL(join(child, 'client.js')).href;
  const found = registry(moduleUrl).nearestPackage(moduleUrl, 'client-fixture');
  assert.equal(found.path, join(dir, 'package.json'));
  assert.equal(found.packageName, 'client-fixture'); assert.equal(found.manifest.name, 'client-fixture');
});
