// Actual boot parser and ConfigEditor class; dependency URLs retain the lock prefix.
// Tests parsing/preflight path identity, not a running Host or hot-reload rollback.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {mkdtemp, rm} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import test from 'node:test';
import {pathToFileURL} from 'node:url';

assert(process.env.DSH_PREFIX && process.env.CONFIG_MODULES, 'Set DSH_PREFIX and CONFIG_MODULES');
function loadedSource(packageName, overrides = {}) {
  const original = join(process.env.DSH_PREFIX, 'node_modules/@deepseek-ai', packageName, 'lib/index.js');
  const require = createRequire(original);
  return readFileSync(join(process.env.CONFIG_MODULES, packageName + '.mjs'), 'utf8')
    .replace(/^import (.+) from "([^"]+)";$/gm, (line, names, name) =>
      name.startsWith('node:') ? line : `import ${names} from ${JSON.stringify(overrides[name] ?? pathToFileURL(require.resolve(name)).href)};`)
    .replaceAll('import.meta.url', JSON.stringify(pathToFileURL(original).href));
}
const bootURL = 'data:text/javascript;base64,' + Buffer.from(loadedSource('dsh-app-boot')).toString('base64');
const boot = await import(bootURL);
const editorSource = loadedSource('dsh-config-editor', {'@deepseek-ai/dsh-app-boot': bootURL});
const {ConfigEditor} = await import('data:text/javascript;base64,' + Buffer.from(editorSource).toString('base64'));
assert.equal(typeof ConfigEditor, 'function', 'actual ConfigEditor can import the added boot export');
assert.equal(typeof boot.parsePatchList, 'function');

const root = await mkdtemp(join(tmpdir(), 'alpha2-config-path-'));
test.after(() => rm(root, {recursive: true, force: true}));
const file = join(root, '配置 with space', 'profile.patch.yml');
for (const name of [join(root, '插件 with space.mjs'), './插件 with space.mjs', '../插件 with space.mjs',
                    pathToFileURL(join(root, '插件 with space.mjs')).href, 'plain-plugin', '@scope/plugin', 'cordis:include']) {
  test(`boot parser preserves insert/edit identity and later override: ${name}`, () => {
    const raw = [{insert: [{id: 'target', name, config: {live: 'old'}}]}];
    const loaded = boot.parsePatchList('test', file, JSON.stringify(raw), 'patches');
    const entry = boot.composeEntries([loaded]).find(row => row.id === 'target');
    raw.push({id: 'target', name: entry.name, config: {live: 'new'}});
    const proposed = boot.parsePatchList('test', file, JSON.stringify(raw), 'patches');
    assert.equal(boot.composeEntries([proposed]).find(row => row.id === 'target').config.live, 'new');
    assert.equal(proposed.at(-1).name, entry.name);
    const overlay = [{id: 'target', name: entry.name, config: {live: 'locked'}}];
    assert.equal(boot.composeEntries([proposed, overlay]).find(row => row.id === 'target').config.live, 'locked');
  });
}

test('nested inserted groups resolve from the patch file, ordinary assertion names stay literal', () => {
  const group = boot.parsePatchList('test', file, JSON.stringify([{insert: [{id: 'group', name: 'cordis:group', group: true,
    config: [{id: 'nested', name: '../嵌套 with space.mjs', config: {}},
             {id: 'deeper', group: true, config: [{id: 'deep', name: './deep.mjs'}]}]}]}]), 'patches');
  assert.equal(group[0].insert[0].config[0].name, pathToFileURL(resolve(root, '嵌套 with space.mjs')).href);
  assert.equal(group[0].insert[0].config[1].config[0].name, pathToFileURL(resolve(root, '配置 with space/deep.mjs')).href);
  const assertions = boot.parsePatchList('test', file, JSON.stringify([{id: 'target', name: './literal.mjs', config: {}}]), 'patches');
  assert.equal(assertions[0].name, './literal.mjs');
});

test('JS expressions survive and malformed patch input fails', () => {
  assert(boot.parsePatchList('test', file, '- id: target\n  disabled: !!js foo.bar\n', 'patches')[0].disabled);
  for (const text of ['{}', '- null', '- [a,b]']) assert.throws(() => boot.parsePatchList('test', file, text, 'patches'));
});
