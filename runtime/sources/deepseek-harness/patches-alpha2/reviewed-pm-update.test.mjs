// Finite real PluginManager method acceptance. Not the original live suites (6/5/4).
// The real boot/Context, updateBundle, installBundle, removeBundle, configure and
// selectBundle run unchanged. Inventory, registry, package execution and reload
// are controlled peers; no pnpm, external network, package scripts or OH backend.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile, readFile, rm } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const prefix = resolve(process.env.DSH_PREFIX);
const work = resolve(process.env.REVIEWED_PM_WORK);
const which = process.env.REVIEWED_PM_CASE;
const { boot } = await import(pathToFileURL(join(prefix, 'node_modules/@deepseek-ai/dsh-app-boot/lib/index.js')));
const NAME = 'reviewed-pm-method-fixture';
const entry = pathToFileURL(join(prefix, 'node_modules/@deepseek-ai/dsh-plugin-manager/lib/index.js')).href;

async function fixture(t, { initial = true, hmr = false } = {}) {
  const root = await mkdtemp(join(work, 'profile-'));
  const previousCwd = process.cwd();
  let ctx;
  t.after(async () => {
    try { await ctx?.fiber.dispose(); }
    finally { process.chdir(previousCwd); await rm(root, { recursive: true, force: true }); }
  });
  const pkg = join(root, 'node_modules', NAME);
  await mkdir(pkg, { recursive: true });
  const manifestFile = join(root, 'package.json');
  const packageFile = join(pkg, 'package.json');
  const readManifest = async () => JSON.parse(await readFile(manifestFile, 'utf8'));
  const save = (path, data) => writeFile(path, JSON.stringify(data), 'utf8');
  const setVersion = async version => save(packageFile, {
    name: NAME, version, type: 'module', exports: { './package.json': './package.json' },
    dsh: { bundle: { patch: './cordis.patch.yml' } },
  });
  await setVersion('1.0.0');
  await writeFile(join(pkg, 'cordis.patch.yml'), '[]\n');
  await save(manifestFile, { name: 'reviewed-method-profile', private: true,
    dependencies: { [NAME]: '1.0.0' }, dsh: { profile: { bundles: initial ? [NAME] : [] } } });
  const main = join(root, 'cordis.yml');
  const patchPath = join(root, 'cordis.patch.yml');
  const rows = [{ insert: [{ id: 'manager', name: entry, config: { fallbackRegistries: [] } }] }];
  await writeFile(main, '[]\n');
  await save(patchPath, rows);
  ctx = await boot('dsh', main, rows, async c => c.provide('profileContext', {
    dir: root, home: root, installAnchor: join(prefix, 'node_modules/@deepseek-ai/dsh/package.json'),
    patchPath, overlayPaths: [], startedBundles: [], telemetryDisabledEnv: '1',
  }));
  const manager = ctx.pluginManager;
  assert.ok(manager, 'real Context boot activated PluginManager');
  const calls = [];
  // Transaction/loader lifecycle is outside this method fixture's claim. This
  // peer runs the real operation callback and folds failures like change().
  manager.change = async (operation, request) => {
    const result = { ...request, application: hmr ? 'applied' : 'restart-required', changed: false };
    try { const outcome = await operation(result); if (outcome !== undefined) result.application = outcome; }
    catch (error) { result.application = 'failed'; result.error = { code: 'operation-error', diagnostic: error.message }; }
    return result;
  };
  if (hmr) manager.ownerContext.provide('hmr', { runExclusive: async action => {
    calls.push('exclusive'); return action();
  } });
  manager.listBundles = async () => {
    const manifest = await readManifest();
    if (!Object.hasOwn(manifest.dependencies, NAME)) return [];
    const installed = JSON.parse(await readFile(packageFile, 'utf8'));
    return [{ name: NAME, installed: true, availability: 'profile', official: false,
      source: `${NAME}@${manifest.dependencies[NAME]}`, version: installed.version,
      removable: true, enabled: manifest.dsh.profile.bundles.includes(NAME) }];
  };
  manager.bundleRows = () => [];
  manager.protectsManager = () => false;
  manager.registries = async () => ({ registry: null, resolved: null, fallbackRegistries: [] });
  manager.reload = async () => { calls.push('reload'); return {}; };
  manager.publishAndReload = async () => { calls.push('publish'); return {}; };
  // The actual install/remove methods reach this one package execution seam.
  manager.runPnpm = async argv => {
    calls.push(argv[0]);
    const manifest = await readManifest();
    if (argv[0] === 'remove') delete manifest.dependencies[NAME];
    else if (argv[0] === 'add') {
      const version = argv[1].slice(NAME.length + 1);
      manifest.dependencies[NAME] = version;
      await setVersion(version);
    } else assert.fail('Unexpected package operation: ' + argv[0]);
    await save(manifestFile, manifest);
    return { exitCode: 0, timedOut: false, output: '' };
  };
  const entered = Promise.withResolvers(), released = Promise.withResolvers();
  manager.checkRegistryUpdate = async () => {
    entered.resolve(); await released.promise;
    return { spec: `${NAME}@2.0.0`, saveExact: true };
  };
  const setSelection = async enabled => {
    const manifest = await readManifest();
    manifest.dsh.profile.bundles = enabled ? [NAME] : [];
    await save(manifestFile, manifest);
  };
  return { manager, calls, entered, released, setSelection, setVersion, readManifest,
    removeDependency: async () => { const m = await readManifest(); delete m.dependencies[NAME]; await save(manifestFile, m); },
    enabled: async () => Number((await readManifest()).dsh.profile.bundles.includes(NAME)),
    version: async () => JSON.parse(await readFile(packageFile, 'utf8')).version };
}

if (which === 'pm01' || which === 'pm02') {
  for (const [scenario, initial, desired] of [
    ['disable-during-check', true, false], ['enable-during-check', false, true],
    ['enabled-control', true, true], ['disabled-control', false, false],
  ]) test(`${which} ${scenario}`, async t => {
    const f = await fixture(t, { initial, hmr: which === 'pm02' });
    const pending = f.manager.updateBundle(NAME, '2.0.0');
    await f.entered.promise;
    try { await f.setSelection(desired); } finally { f.released.resolve(); }
    const result = await pending;
    assert.notEqual(result.result.application, 'failed', JSON.stringify(result));
    assert.equal(await f.version(), '2.0.0');
    assert.equal(f.calls.filter(c => c === 'add').length, 1);
    assert.equal(f.calls.filter(c => c === 'remove').length, which === 'pm02' ? 1 : 0);
    if (which === 'pm02') assert.ok(f.calls.includes('exclusive'), 'real configure executes HMR peer');
    assert.equal(await f.enabled(), Number(desired));
  });
} else if (which === 'pm03') {
  for (const scenario of ['newer-update', 'removed', 'normal-update', 'explicit-replace']) {
    test(`pm03 ${scenario}`, async t => {
      const f = await fixture(t, { hmr: true });
      if (scenario === 'explicit-replace') {
        // No expectedFrom means a normal explicit removal remains allowed.
        await f.setVersion('3.0.0');
        const result = await f.manager.removeBundle(NAME);
        assert.notEqual(result.application, 'failed', JSON.stringify(result));
        assert.equal(f.calls.filter(c => c === 'remove').length, 1);
        return;
      }
      const pending = f.manager.updateBundle(NAME, '2.0.0');
      await f.entered.promise;
      try {
        if (scenario === 'newer-update') await f.setVersion('3.0.0');
        if (scenario === 'removed') await f.removeDependency();
      } finally { f.released.resolve(); }
      const result = await pending;
      if (scenario === 'normal-update') {
        assert.notEqual(result.result.application, 'failed', JSON.stringify(result));
        assert.equal(await f.version(), '2.0.0');
        assert.equal(f.calls.filter(c => c === 'add').length, 1);
      } else {
        // First assert the forbidden side effect count; baseline/negative must
        // fail here for newer-update, not on setup or an unrelated error.
        assert.equal(f.calls.filter(c => c === 'remove').length, 0);
        assert.equal(f.calls.filter(c => c === 'add').length, 0);
        assert.equal(result.step, 'remove');
        assert.equal(result.result.application, 'failed');
        if (scenario === 'newer-update') {
          assert.match(result.result.error.diagnostic, /changed while checking the update from 1\.0\.0/);
          assert.equal(await f.version(), '3.0.0');
          assert.equal(await f.enabled(), 1);
          assert.equal(f.calls.filter(c => c === 'reload').length, 0);
        }
      }
    });
  }
} else throw Error('Unknown finite PM case: ' + which);
