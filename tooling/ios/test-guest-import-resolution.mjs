import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFile, mkdtemp, mkdir, writeFile, rm, unlink } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import test from 'node:test';
import { auditImports } from '../../runtime/ohos/package/audit-imports.mjs';

const esbuild = resolve(process.env.OHOS_ESBUILD_PREFIX);
const loader = (await readFile(new URL('../../runtime/ios/guest/overrides.mjs', import.meta.url), 'utf8')).replace(/\r\n/g, '\n');
// Derive exactly the production whitelist, rather than a parallel test whitelist.
const approved = JSON.parse(loader.match(/const approved = new Set\((\[[^\n]+\])\);/)[1]);
const original = 'runtime/ohos/process/runtime.mjs';
const replacement = 'runtime/ios/guest/overrides/' + original;

async function fixture(body) {
  const root = await mkdtemp(join(tmpdir(), 'ios-canonical-import-'));
  const put = async (name, source) => {
    const path = join(root, name);
    await mkdir(dirname(path), { recursive: true });
    await writeFile(path, source);
  };
  const mapping = Object.fromEntries(approved.map(name => [name, 'runtime/ios/guest/overrides/' + name]));
  try {
    for (const name of approved) {
      await put(name, "export const identity = 'original';\n");
      await put(mapping[name], "export const identity = 'guest';\n");
    }
    await put('runtime/ios/guest/overrides.mjs', loader);
    await put('runtime/ios/guest/overrides.json', JSON.stringify(mapping));
    await put(original, "throw new Error('Original source must not execute');\n");
    await put(replacement, "import { value } from './dependency.mjs';\nexport { nested } from './dependency.mjs';\nexport const identity = [value, import.meta.url];\nexport const dynamic = () => import('./dynamic.mjs');\n");
    await put('runtime/ohos/process/dependency.mjs', "import { nested } from './nested.mjs'; export { nested }; export const value = 'canonical-' + nested;\n");
    await put('runtime/ohos/process/nested.mjs', "export const nested = 'sibling';\n");
    await put('runtime/ohos/process/dynamic.mjs', "export const dynamic = 'canonical-dynamic';\n");
    await body({ root, put, mapping });
  } finally { await rm(root, { recursive: true, force: true }); }
}

function run(root) {
  const source = `import assert from 'node:assert/strict';
    import { registerHooks } from 'node:module';
    const edges = [];
    registerHooks({ resolve(specifier, context, next) {
      const result = next(specifier, context); edges.push([specifier, context.parentURL, result.url]); return result;
    } });
    await import(${JSON.stringify(pathToFileURL(join(root, 'runtime/ios/guest/overrides.mjs')).href)});
    const canonical = ${JSON.stringify(pathToFileURL(join(root, original)).href)};
    const actual = await import(canonical);
    assert.deepEqual(actual.identity, ['canonical-sibling', canonical]);
    assert.equal(actual.nested, 'sibling');
    assert.equal((await actual.dynamic()).dynamic, 'canonical-dynamic');
    assert.equal(actual, await import(canonical));
    assert(edges.some(([s,p,u]) => s === './dependency.mjs' && p === canonical && u === new URL(s,canonical).href));
    console.log(JSON.stringify({ canonical, identity: actual.identity, edges }));`;
  return spawnSync(process.execPath, ['--input-type=module', '-'], { input: source, encoding: 'utf8' });
}

test('production Node24 load hook retains canonical URL, relative graph, identity and dynamic resolution', async () => {
  assert.equal(process.versions.node.split('.')[0], '24', 'Run the production hook contract on Node24');
  await fixture(async ({ root }) => {
    const actual = run(root);
    assert.equal(actual.status, 0, actual.stdout + actual.stderr);
    const report = await auditImports(root, esbuild);
    assert.equal(report.passed, true, JSON.stringify(report.errors));
    const edges = report.imports.filter(row => row.importer === replacement);
    assert.equal(edges.length, 3);
    assert(edges.every(row => row.canonicalImporter === original));
    assert(edges.every(row => row.resolved.startsWith('runtime/ohos/process/')));
    assert.equal(report.files.filter(row => row.path.startsWith('runtime/ios/guest/overrides/')).length, 9);
  });
});

test('missing canonical static sibling fails both real loader and audit; unrelated static errors remain', async () => {
  await fixture(async ({ root, put }) => {
    await unlink(join(root, 'runtime/ohos/process/dependency.mjs'));
    const actual = run(root);
    assert.notEqual(actual.status, 0);
    assert.match(actual.stderr, /ERR_MODULE_NOT_FOUND/);
    await put('unrelated.mjs', "import './still-missing.mjs';\n");
    const report = await auditImports(root, esbuild);
    assert.equal(report.passed, false);
    assert(report.errors.some(row => row.importer === replacement && row.specifier === './dependency.mjs'));
    assert(report.errors.some(row => row.importer === 'unrelated.mjs' && row.specifier === './still-missing.mjs'));
  });
});

test('only exact production loader and bijective inventoried mapping opt into canonical resolution', async () => {
  const mutations = [
    async ({ put }) => put('runtime/ios/guest/overrides.mjs', loader + '\n// changed\n'),
    async ({ put, mapping }) => put('runtime/ios/guest/overrides.json', JSON.stringify({ ...mapping, [original]: mapping[approved[0]] })),
    async ({ put, mapping }) => put('runtime/ios/guest/overrides.json', JSON.stringify({ ...mapping, [original]: '../outside.mjs' })),
    async ({ root }) => unlink(join(root, original)),
    async ({ root }) => unlink(join(root, replacement)),
    async ({ root }) => unlink(join(root, 'runtime/ios/guest/overrides.json')),
    async ({ put }) => put('runtime/ios/guest/overrides/unlisted.mjs', 'export const unused = 1;'),
  ];
  for (const mutate of mutations) await fixture(async f => {
    await mutate(f);
    await assert.rejects(auditImports(f.root, esbuild), /iOS override/);
  });
});
