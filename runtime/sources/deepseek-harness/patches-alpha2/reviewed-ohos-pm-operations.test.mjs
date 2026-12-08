// Fresh actual public modules; filesystem, profile and execa peers are controlled.
import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { pathToFileURL } from 'node:url';
import { join } from 'node:path';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
const input = globalThis[Symbol.for('dsh.reviewed.pm.operations')];
assert(input?.source && process.env.REVIEWED_PM_PREFIX);
const cliSource = readFileSync(join(process.env.REVIEWED_PM_PREFIX, 'node_modules/@deepseek-ai/dsh/lib/plugin-Dwxob4iV.js'), 'utf8');
const key = Symbol.for('dsh.reviewed.pm.operation-peers');
const states = new Map(); globalThis[key] = states;
let sequence = 0, operationsHits = 0, cliHits = 0;
async function arm(source, platform, mode, { profile = 'web', missing = false, args = ['remove', 'example'] } = {}) {
  const id = String(++sequence), effects = []; let exists = !missing;
  const root = pathToFileURL(join(process.env.REVIEWED_PM_WORK, 'memory-peer-' + id)).href;
  const operationUrl = root + '/operations.mjs', cliUrl = root + '/cli.mjs';
  const absent = () => { throw Object.assign(new Error('controlled missing file'), { code: 'ENOENT' }); };
  const fs = { existsSync: () => exists, readFileSync: path => String(path).endsWith('package.json') ? '{}' : absent(),
    mkdir: async path => { effects.push(['mkdir', path]); },
    mkdtemp: async path => { effects.push(['mkdtemp', path]); return path + 'fixture'; },
    open: async path => { effects.push(['open', path]); return { writeFile: async () => {}, close: async () => {}, [Symbol.asyncDispose]: async () => {} }; },
    rm: async path => { effects.push(['rm', path]); } };
  const boot = { assertBundlePlatform() {}, UnsupportedBundlePlatformError: class extends Error {}, bundlePatchPaths: () => [],
    initProfile(path) { effects.push(['initProfile', path]); exists = true; }, readProfileManifest: () => ({}),
    resolveBundleDir: () => '/fixture/bundle', resolveProfileDir: () => '/fixture/profile', loadOverlayPatches: () => [], composeEntries: () => [],
    readProfileVersionExemptions: () => [], evaluatePluginCompatibility: () => undefined, pluginCompatibilityWarning: () => '',
    setProfileVersionExemption: async () => {}, readProfileCompatibility: () => ({ warnings: [] }) };
  const peers = {
    'node:fs': fs, 'node:fs/promises': fs,
    'execa': { execa(command, argv) { effects.push(['execa', command, argv]); throw Object.assign(new Error('controlled execa reached'), { code: 'CONTROLLED_EXECA_BOUNDARY' }); } },
    '@deepseek-ai/dsh-atomic-write': { withFileLock: async (path, fn) => { effects.push(['lock', path]); return fn(); }, writeFileAtomic: async path => { effects.push(['writeFileAtomic', path]); } },
    '@deepseek-ai/dsh-app-boot': boot, '@deepseek-ai/dsh-official-bundles': { PROFILE_TEMPLATES: {}, DEFAULT_PROFILE_BUNDLES: [] },
    '@deepseek-ai/dsh-subprocess': { scrubbedParentEnv: () => ({}) }, './install-spec.js': { parseInstallSpec: () => ({ kind: 'registry', spec: 'example' }) },
    './run-tree.js': { awaitTreeGone: async () => {}, leadsOwnGroup: () => false, treeAlive: () => false }, './failure.js': { incompatiblePlugin: value => value },
    './profile-boot-B4GGRkBK.js': { t: '/fixture/install/package.json' },
  };
  states.set(id, peers);
  const urls = new Map(Object.keys(peers).map((name, index) => [root + '/peer-' + index + '.mjs', name]));
  const byName = new Map([...urls].map(([url, name]) => [name, url]));
  const hook = registerHooks({ resolve(specifier, context, next) {
    if (context.parentURL === operationUrl || context.parentURL === cliUrl) {
      if (specifier === '@deepseek-ai/dsh-plugin-manager/operations') return { url: operationUrl, shortCircuit: true };
      if (byName.has(specifier)) return { url: byName.get(specifier), shortCircuit: true };
      if (!['node:events', 'node:string_decoder', 'node:path'].includes(specifier)) throw new Error('Uncontrolled import: ' + specifier);
    }
    if (specifier === operationUrl || specifier === cliUrl) return { url: specifier, shortCircuit: true };
    return next(specifier, context);
  }, load(url, context, next) {
    if (url === operationUrl) { operationsHits++; return { format: 'module', source, shortCircuit: true }; }
    if (url === cliUrl) { cliHits++; return { format: 'module', source: cliSource, shortCircuit: true }; }
    if (urls.has(url)) {
      const name = urls.get(url), peer = peers[name];
      return { format: 'module', shortCircuit: true, source: `const p=globalThis[Symbol.for('dsh.reviewed.pm.operation-peers')].get(${JSON.stringify(id)})[${JSON.stringify(name)}];` + Object.keys(peer).map(name => `export const ${name}=p.${name};`).join('') };
    }
    return next(url, context);
  } });
  const descriptor = Object.getOwnPropertyDescriptor(process, 'platform');
  Object.defineProperty(process, 'platform', { ...descriptor, value: platform });
  let code;
  try {
    if (mode === 'cli') {
      const cli = await import(cliUrl); await cli.runPlugin(profile, args, { command: 'fixture-pnpm' });
    } else {
      const operations = await import(operationUrl);
      if (mode === 'registry') await operations.readProfileRegistry('/fixture/profile', {});
      else if (mode === 'view') await operations.viewProfilePackage('/fixture/profile', 'example', { fields: [] });
      else await operations.runProfilePnpm({ profile, dir: '/fixture/profile', cwd: '/caller', installAnchor: '/fixture/install/package.json' }, args, { execution: 'cli', outputBytes: 100 });
    }
  } catch (error) { code = error.code; }
  finally { Object.defineProperty(process, 'platform', descriptor); hook.deregister(); states.delete(id); }
  return { code, effects };
}
const modes = ['cli', 'direct', 'registry', 'view'];
test('public CLI and all four operations entrances reject OH before every controlled side effect', async () => {
  for (const mode of modes) {
    const result = await arm(input.source, 'openharmony', mode);
    assert.equal(result.code, 'ERR_OHOS_PLUGIN_INSTALL_UNAVAILABLE', mode); assert.deepEqual(result.effects, [], mode);
  }
  for (const profile of ['web', 'desktop']) for (const args of [['add', 'example'], ['update', 'example'], ['remove', 'example']]) {
    const result = await arm(input.source, 'openharmony', 'cli', { profile, args });
    assert.equal(result.code, 'ERR_OHOS_PLUGIN_INSTALL_UNAVAILABLE');
    if (profile === 'desktop') assert.deepEqual(result.effects.map(row => row[0]), ['lock'], 'Desktop CLI already owns its profile lock before calling operations');
    else assert.deepEqual(result.effects, []);
  }
  const missing = await arm(input.source, 'openharmony', 'cli', { missing: true });
  assert.equal(missing.code, 'ERR_OHOS_PLUGIN_INSTALL_UNAVAILABLE'); assert.deepEqual(missing.effects, []);
});
test('disabled original four guards expose actual CLI profile writes and execa on OH', async () => {
  const calls = input.source.match(/^    requirePackageManager\(\);$/gm) ?? []; assert.equal(calls.length, 4);
  const disabled = input.source.replace(/^    requirePackageManager\(\);$/gm, '    // negative: original public guard disabled');
  for (const mode of modes) {
    const result = await arm(disabled, 'openharmony', mode);
    assert.equal(result.code, 'CONTROLLED_EXECA_BOUNDARY', mode); assert(result.effects.some(row => row[0] === 'execa'));
  }
  const missing = await arm(disabled, 'openharmony', 'cli', { missing: true });
  assert(missing.effects.some(row => row[0] === 'initProfile')); assert(missing.effects.some(row => row[0] === 'open'));
});
test('non-OH actual CLI and public operation paths preserve the original peer behavior', async () => {
  const disabled = input.source.replace(/^    requirePackageManager\(\);$/gm, '    // baseline: public guard disabled');
  for (const mode of modes) {
    const original = await arm(disabled, 'linux', mode), fixed = await arm(input.source, 'linux', mode);
    assert.equal(fixed.code, 'CONTROLLED_EXECA_BOUNDARY', mode);
    assert.deepEqual(fixed, original, mode);
  }
});
test.after(() => {
  delete globalThis[key];
  assert.equal(operationsHits, 24); assert.equal(cliHits, 12);
  console.log('# REVIEWED_PM_OPERATIONS ' + JSON.stringify({ operationsHits, cliHits, sourceSha256: createHash('sha256').update(input.source).digest('hex'), cliSha256: createHash('sha256').update(cliSource).digest('hex'), controlledBoundaries: ['filesystem', 'profile lock/init', 'execa'], realWrites: 0, realSubprocesses: 0 }));
});
