// Exact candidate methods with explicit POSIX filesystem seams; no real process launch.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createRequire} from 'node:module';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';
assert(process.env.DSH_PREFIX && process.env.DIRECT_MODULES, 'Set DSH_PREFIX and DIRECT_MODULES');
const require = createRequire(path.join(process.env.DSH_PREFIX, 'package.json'));
const {parse} = require('acorn');
const {simple} = require('acorn-walk');
function moduleSource(name) {return fs.readFileSync(path.join(process.env.DIRECT_MODULES, name + '.mjs'), 'utf8');}
function declarations(name, names) {
  const source = moduleSource(name), rows = [];
  simple(parse(source, {ecmaVersion: 'latest', sourceType: 'module'}), {FunctionDeclaration(node) {
    if (names.includes(node.id.name)) rows.push(source.slice(node.start, node.end));
  }});
  assert.equal(rows.length, names.length); return rows.join('\n');
}
function method(name, className, methodName) {
  const source = moduleSource(name); let found;
  simple(parse(source, {ecmaVersion: 'latest', sourceType: 'module'}), {VariableDeclarator(node) {
    if (node.id.name === className && node.init?.type === 'ClassExpression') {
      found = node.init.body.body.find(row => row.key?.name === methodName);
    }
  }});
  assert(found, `${className}.${methodName}`); return source.slice(found.start, found.end);
}
class FsError extends Error {constructor(message, code) {super(message); this.code = code;}}
const direct = {
  toHost: value => value.startsWith('/guest') ? '/host' + value.slice(6) : value,
  containsExecutionPath: value => value === '/host' || value.startsWith('/host/'),
  requiresProot: value => value.startsWith('/host/needs-proot'),
};
function filesystem(mapping, realpath = async value => value) {
  const context = { ...path.posix, FsError, brandString: value => value,
    process: {platform: 'linux', cwd: () => '/host'},
    realpath$1: realpath, stat: async () => ({isDirectory: () => true}),
    isENOENT: error => error.code === 'ENOENT', isENOTDIR: error => error.code === 'ENOTDIR',
    fsErrorFromErrno: (_op, _path, error) => error,
    [Symbol.for('dsh.go.direct')]: mapping,
  };
  return vm.runInNewContext(declarations('dsh-fs-local', ['localDisplayPath', 'resolveLocalTarget'])
    + '\n({localDisplayPath, resolveLocalTarget})', context);
}

test('Direct display and identity both use translated host paths', async () => {
  const api = filesystem(direct); const result = await api.resolveLocalTarget('/guest/project', 'file');
  assert.equal(result.displayPath, '/host/project/file'); assert.equal(result.targetKey, '/host/project/file');
});
test('without Direct the existing execution-world path behavior is preserved', async () => {
  const result = await filesystem(undefined).resolveLocalTarget('/guest/project', 'file');
  assert.equal(result.displayPath, '/guest/project/file'); assert.equal(result.targetKey, '/guest/project/file');
});
test('resolved symlink escape is rejected even if display path was in bounds', async () => {
  await assert.rejects(filesystem(direct, async () => '/outside/file').resolveLocalTarget('/guest', 'link'),
    error => error.code === 'FS_IO_ERROR');
});
test('L2S/proot-only path is rejected before filesystem inspection', async () => {
  let reads = 0;
  await assert.rejects(filesystem(direct, async value => {reads++; return value;}).resolveLocalTarget('/guest', 'needs-proot/file'),
    error => error.code === 'FS_IO_ERROR'); assert.equal(reads, 0);
});
test('missing target uses its checked nearest ancestor and preserves missing suffix', async () => {
  const result = await filesystem(direct, async value => {
    if (value.endsWith('/missing')) throw Object.assign(new Error('missing'), {code: 'ENOENT'});
    return value;
  }).resolveLocalTarget('/guest/project', 'missing');
  assert.equal(result.targetKey, '/host/project/missing');
});
test('nearest existing ancestor that escapes Direct root remains rejected', async () => {
  await assert.rejects(filesystem(direct, async value => {
    if (value.endsWith('/missing')) throw Object.assign(new Error('missing'), {code: 'ENOENT'});
    return '/outside';
  }).resolveLocalTarget('/guest/project', 'missing'), error => error.code === 'FS_IO_ERROR');
});

test('working directory translation preserves projection and fallback behavior', () => {
  const code = method('dsh-working-directory', 'WorkingDirectoryService', 'get');
  const value = vm.runInNewContext('({' + code + '})', {[Symbol.for('dsh.go.direct')]: direct});
  value.defaultDirectory = '/guest/default'; value.workingDirectoryProjectionHandle = {stateOf: session => session.cwd};
  assert.equal(value.get({cwd: '/guest/moved'}), '/host/moved');
  assert.equal(value.get({}), '/host/default');
});

test('executable mapping runs before upstream absolute-path validation and executable probe', async () => {
  const code = method('dsh-subprocess-local', 'LocalSubprocessRuntime', 'resolveExecutable');
  const probed = [];
  class SubprocessExecutableNotFoundError extends Error {}
  const value = vm.runInNewContext('({' + code + '})', {
    [Symbol.for('dsh.go.direct')]: {executable: value => value === '/guest/bin/node' ? '/host/bin/node' : value},
    isAbsolute: path.posix.isAbsolute, process: {platform: 'linux'}, childEnv: value => value,
    isExecutableFile: async value => {probed.push(value); return true;}, SubprocessExecutableNotFoundError,
  });
  assert.equal(await value.resolveExecutable('/guest/bin/node', {}), '/host/bin/node');
  assert.deepEqual(probed, ['/host/bin/node']);
  await assert.rejects(value.resolveExecutable('./relative', {}), /relative path/);
  const reason = new Error('cancelled');
  await assert.rejects(value.resolveExecutable('/guest/bin/node', {}, AbortSignal.abort(reason)), error => error === reason);
  assert.equal(probed.length, 1);
});

test('alpha2 policy keeps session-root precedence and invalid-root errors after mapping', () => {
  const code = method('dsh-sandbox-policy', 'SandboxPolicyService', 'sessionWorkspaceRoot');
  class SandboxInvalidRootError extends Error {}
  const value = vm.runInNewContext('({' + code + '})', {
    [Symbol.for('dsh.go.direct')]: direct, SandboxInvalidRootError,
    isExecutionWorldPath: name => path.posix.isAbsolute(name) && !name.includes('\0'),
  });
  value.workspaceRoot = '/host/default'; value.ctx = {get: () => undefined};
  assert.equal(value.sessionWorkspaceRoot(undefined), '/host/default');
  assert.equal(value.sessionWorkspaceRoot({header: {cwd: '/guest/project'}}), '/host/project');
  assert.equal(value.sessionWorkspaceRoot({header: {}}), '/host/default');
  assert.throws(() => value.sessionWorkspaceRoot({header: {cwd: 'relative'}}), SandboxInvalidRootError);
  assert.throws(() => value.sessionWorkspaceRoot({header: {cwd: '/guest/x\0y'}}), SandboxInvalidRootError);
  value.ctx.get = () => ({get: () => '/guest/current'});
  assert.equal(value.sessionWorkspaceRoot({header: {cwd: '/guest/original'}}), '/host/current');
});
