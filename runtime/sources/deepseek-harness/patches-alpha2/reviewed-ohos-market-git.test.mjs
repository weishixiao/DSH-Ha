// Actual staged RepositoryCache methods. Only execa and this module's filesystem
// imports are recording boundaries; no method slicing/replacement or real Git/IO.
import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks, syncBuiltinESMExports } from 'node:module';
import childProcess from 'node:child_process';
import { join } from 'node:path';
const moduleUrl = process.env.REVIEWED_OHOS_MODULE;
assert(moduleUrl, 'REVIEWED_OHOS_MODULE is required');
const marker = Symbol.for('dsh.go.ohos.sim');
const key = Symbol.for('dsh.reviewed.market.boundaries');
const state = { calls: [], fsCalls: [], resolutions: [], execaLoads: 0, execaTotalCalls: 0,
  spawnAttempts: 0, answer: () => Buffer.alloc(0) };
globalThis[key] = state;
const savedProcessMethods = new Map();
for (const name of ['spawn', 'spawnSync', 'exec', 'execSync', 'execFile', 'execFileSync', 'fork']) {
  savedProcessMethods.set(name, childProcess[name]);
  childProcess[name] = () => { state.spawnAttempts++; throw new Error('UNMOCKED_PROCESS_TRIPWIRE:' + name); };
}
const originalSpawn = childProcess.ChildProcess.prototype.spawn;
childProcess.ChildProcess.prototype.spawn = function () {
  state.spawnAttempts++;
  throw new Error('UNMOCKED_PROCESS_TRIPWIRE:ChildProcess.spawn');
};
syncBuiltinESMExports();
// Resolver contract is exercised by the Python tests using a real Node parent
// import of execa. URI spelling differences must not bypass the boundary.
function normalizedModuleUrl(value) {
  return decodeURIComponent(new URL(value).href).toLowerCase();
}
function boundaryFor(specifier, parentURL, targetURL) {
  if (!parentURL || normalizedModuleUrl(parentURL) !== normalizedModuleUrl(targetURL)) return undefined;
  if (specifier === 'execa') return 'execa';
  if (specifier === 'node:fs') return 'fs';
  if (specifier === 'node:fs/promises') return 'promises';
}
const virtual = name => new URL('./.reviewed-market-' + name + (name === 'execa' ? '.cjs' : '.mjs'), import.meta.url).href;
const execaUrl = virtual('execa'), fsUrl = virtual('fs'), promisesUrl = virtual('promises');
const hook = registerHooks({
  resolve(specifier, context, next) {
    // Scope filesystem substitutions to the actual target, leaving all imported
    // dependency implementations intact (including the predecessor overlay).
    const boundary = boundaryFor(specifier, context.parentURL, moduleUrl);
    if (boundary) {
      state.resolutions.push({ specifier, parentURL: context.parentURL, boundary });
      return { url: { execa: execaUrl, fs: fsUrl, promises: promisesUrl }[boundary], shortCircuit: true };
    }
    return next(specifier, context);
  },
  load(url, context, next) {
    const read = 'globalThis[Symbol.for("dsh.reviewed.market.boundaries")]';
    if (url === execaUrl) {
      state.execaLoads++;
      return { format: 'commonjs', shortCircuit: true, source: `
      exports.execa = async function(file,args,options){
        const state=${read};state.execaTotalCalls++;state.calls.push({file,args,options});
        return {stdout:state.answer(args),stderr:Buffer.alloc(0),failed:false,isMaxBuffer:false,shortMessage:''};
      };` };
    }
    if (url === fsUrl) return { format: 'module', shortCircuit: true, source: `
      export function existsSync(path){${read}.fsCalls.push({name:'existsSync',path});return true;}` };
    if (url === promisesUrl) return { format: 'module', shortCircuit: true, source: `
      export async function utimes(path,...times){${read}.fsCalls.push({name:'utimes',path});}
      export async function readdir(path,options){${read}.fsCalls.push({name:'readdir',path,options});return [];}
      export async function stat(){throw new Error('UNEXPECTED_STAT');}
      export async function mkdir(){throw new Error('UNEXPECTED_MKDIR');}
      export async function mkdtemp(){throw new Error('UNEXPECTED_MKDTEMP');}
      export async function rename(){throw new Error('UNEXPECTED_RENAME');}
      export async function rm(){throw new Error('UNEXPECTED_RM');}` };
    return next(url, context);
  },
});
const { RepositoryCache } = await import(moduleUrl);
const { DetailFailure } = await import(new URL('../../dsh-plugin-detail/lib/index.js', moduleUrl).href);
test.after(() => {
  try {
    console.log('# REVIEWED_MARKET_BOUNDARY ' + JSON.stringify({ resolutions: state.resolutions,
      execaLoads: state.execaLoads, execaCalls: state.execaTotalCalls, spawnAttempts: state.spawnAttempts }));
    assert(state.resolutions.some(row => row.specifier === 'execa'), 'actual execa dependency was intercepted');
    assert.equal(state.execaLoads, 1);
    assert.equal(state.execaTotalCalls, 6, 'one git plus five normal commit commands');
    assert.equal(state.spawnAttempts, 0, 'no process execution escaped the boundary');
  } finally {
    hook.deregister();
    for (const [name, value] of savedProcessMethods) childProcess[name] = value;
    childProcess.ChildProcess.prototype.spawn = originalSpawn;
    syncBuiltinESMExports();
    delete globalThis[key];
  }
});
const root = join(process.cwd(), 'virtual-market-cache');
const repository = { dir: join(root, 'repository.git'), url: 'https://fixture.invalid/owner/repo.git', policy: 'detail' };
const command = args => {
  let index = 0;
  while (args[index] === '-c') index += 2;
  return args.slice(index);
};
function setup(t, platform = 'linux', sim = false) {
  const prior = Object.getOwnPropertyDescriptor(process, 'platform');
  const priorMarker = Object.getOwnPropertyDescriptor(globalThis, marker);
  Object.defineProperty(process, 'platform', { ...prior, value: platform });
  if (sim) globalThis[marker] = true; else delete globalThis[marker];
  state.calls.length = 0;
  state.fsCalls.length = 0;
  state.answer = () => Buffer.from('fixture output\n');
  t.mock.method(globalThis, 'fetch', () => { throw new Error('OUTBOUND_NETWORK_TRIPWIRE'); });
  t.after(() => {
    Object.defineProperty(process, 'platform', prior);
    if (priorMarker) Object.defineProperty(globalThis, marker, priorMarker); else delete globalThis[marker];
  });
  const lifetime = new AbortController();
  const cache = new RepositoryCache({ dir: root, maxRepositoryBytes: 65536, maxCacheBytes: 131072,
    timeoutMs: 1000, ttlMs: 1000, transports: ['https'], lifetime: lifetime.signal, sizePollMs: 200 });
  return { cache, lifetime };
}

test('native and simulated OH reject actual git before execa or filesystem access', async t => {
  const { cache } = setup(t, 'openharmony');
  const signal = new AbortController().signal;
  await assert.rejects(cache.git(repository, ['--version'], signal), /OpenHarmony.*git/);
  Object.defineProperty(process, 'platform', { ...Object.getOwnPropertyDescriptor(process, 'platform'), value: 'linux' });
  globalThis[marker] = true;
  await assert.rejects(cache.git(repository, ['--version'], signal), /OpenHarmony.*git/);
  assert.deepEqual(state.calls, []);
  assert.deepEqual(state.fsCalls, []);
});

test('non-OH actual git passes policy argv, limits and cancellation through execa', async t => {
  const { cache } = setup(t);
  const call = new AbortController(), stop = new AbortController();
  const repo = { ...repository, policy: 'index' };
  const result = await cache.git(repo, ['show', '--format=%H', 'HEAD'], call.signal, stop.signal, 1234);
  assert.equal(state.calls.length, 1);
  const captured = state.calls[0];
  assert.equal(captured.file, 'git');
  assert.deepEqual(command(captured.args), ['show', '--format=%H', 'HEAD']);
  for (const value of ['core.askPass=', 'core.hooksPath=/dev/null', 'protocol.allow=never',
    'protocol.https.allow=always', 'http.followRedirects=false']) assert(captured.args.includes(value), value);
  assert.equal(captured.options.cwd, repository.dir);
  assert.equal(captured.options.extendEnv, false);
  assert.equal(captured.options.stdin, 'ignore');
  assert.equal(captured.options.encoding, 'buffer');
  assert.equal(captured.options.reject, false);
  assert.equal(captured.options.timeout, 1000);
  assert.deepEqual(captured.options.maxBuffer, { stdout: 1234, stderr: 65536 });
  assert.equal(captured.options.env.GIT_ALLOW_PROTOCOL, 'https:ssh');
  assert.equal(captured.options.env.GIT_TERMINAL_PROMPT, '0');
  assert.equal(captured.options.killDescendants, true);
  assert.equal(captured.options.killSignal, 'SIGKILL');
  assert.equal(captured.options.cancelSignal.aborted, false);
  stop.abort();
  assert.equal(captured.options.cancelSignal.aborted, true);
  assert.equal(result.failed, false);
  assert.deepEqual(result.stdout, Buffer.from('fixture output\n'));
  assert.deepEqual(state.fsCalls, []);
});

test('actual three-argument commit resolves head through version/fetch/ref updates', async t => {
  const { cache } = setup(t);
  const sha = '1234567890abcdef1234567890abcdef12345678';
  const outputs = new Map([
    [JSON.stringify(['--version']), Buffer.from('git version fixture\n')],
    [JSON.stringify(['config', 'remote.origin.url']), Buffer.from(repository.url + '\n')],
    [JSON.stringify(['fetch', '--quiet', '--depth', '1', '--filter=blob:none', '--no-tags', '--', 'origin', 'HEAD']), Buffer.alloc(0)],
    [JSON.stringify(['rev-parse', 'FETCH_HEAD']), Buffer.from(sha + '\n')],
    [JSON.stringify(['update-ref', 'refs/dsh/' + sha, sha]), Buffer.alloc(0)],
  ]);
  state.answer = args => {
    const cmd = command(args), output = outputs.get(JSON.stringify(cmd));
    assert.notEqual(output, undefined, 'unexpected git command: ' + JSON.stringify(cmd));
    return output;
  };
  const resolved = await cache.commit(repository, { kind: 'head' }, new AbortController().signal);
  assert.equal(resolved, sha);
  assert.deepEqual(state.calls.map(c => command(c.args)), [...outputs.keys()].map(k => JSON.parse(k)));
  assert.equal(state.calls[0].options.cwd, root, 'version admission runs in cache root');
  assert.equal(state.calls[0].options.maxBuffer.stdout, 1024);
  assert(state.calls.slice(1).every(c => c.options.cwd === repository.dir));
  assert.equal(cache.gitStarts, true);
  assert.equal(cache.heads.get(repository.url).value, sha);
  assert.equal(state.fsCalls.filter(c => c.name === 'existsSync').length, 1);
  assert.equal(state.fsCalls.filter(c => c.name === 'utimes').length, 1);
  assert(state.fsCalls.some(c => c.name === 'readdir' && c.options.recursive === true), 'real watched fetch measures repository');
  assert(state.fsCalls.some(c => c.name === 'readdir' && c.path === root), 'real eviction inspects cache root');
});

test('OH actual commit wraps admission failure as git-unavailable without IO', async t => {
  const { cache } = setup(t, 'linux', true);
  await assert.rejects(cache.commit(repository, { kind: 'head' }, new AbortController().signal), error => {
    assert(error instanceof DetailFailure);
    assert.equal(error.reason, 'git-unavailable');
    assert.match(error.message, /OpenHarmony.*git/);
    assert(error.cause instanceof Error);
    return true;
  });
  assert.equal(cache.gitStarts, false);
  assert.deepEqual(state.calls, []);
  assert.deepEqual(state.fsCalls, []);
});
