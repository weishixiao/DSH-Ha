// Run against a separately composed alpha2 prefix, without changing runtime pins:
// DSH_PREFIX=/path/to/prefix node --test this-file.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { randomBytes, randomUUID } from 'node:crypto';
import { registerHooks, syncBuiltinESMExports } from 'node:module';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import test from 'node:test';

assert.ok(process.env.DSH_PREFIX, 'Set DSH_PREFIX to the complete alpha2 prefix');
const prefix = resolve(process.env.DSH_PREFIX);
const packageURL = name => pathToFileURL(join(prefix, 'node_modules/@deepseek-ai', name, 'lib/index.js')).href;
const mcpURL = packageURL('dsh-mcp-client');
const hooks = registerHooks({ resolve(specifier, context, next) {
  if (specifier === '@deepseek-ai/dsh-mcp-client' && context.parentURL?.includes('/runtime/ios/phone/plugin.mjs'))
    return { url: mcpURL, shortCircuit: true };
  return next(specifier, context);
} });
const [{ Context }, { ToolsService }, { Session }, plugin] = await Promise.all([
  import(packageURL('cordis')), import(packageURL('dsh-tools')), import(packageURL('dsh-session')),
  import(new URL('../../../ios/phone/plugin.mjs', import.meta.url)),
]);
const ios = new URL('../../../ios/', import.meta.url);
const execution = (signal = new AbortController().signal) => ({
  token: Symbol('synthetic-execution'), signal, callId: 'synthetic-call',
  agent: { session: Session.create('synthetic-session'), options: {} },
});

async function fixture(t) {
  const directory = await fs.mkdtemp(join(tmpdir(), 'ios-alpha2-api-'));
  await fs.chmod(directory, 0o700);
  const runId = randomUUID(), token = randomBytes(32).toString('hex');
  const ctx = new Context();
  // Real alpha2 registry, with only the prompt-rendering consumer stubbed.
  ctx.provide('systemPrompt', { tools: () => () => {} });
  const tools = new ToolsService(ctx);
  const originalBinding = process._linkedBinding;
  process._linkedBinding = name => name === 'dsh_ios_phone' ? { consume(id) { assert.equal(id, runId); return token; } } : originalBinding(name);
  const originalGetuid = process.getuid;
  if (!originalGetuid) process.getuid = () => 0;
  // Windows lacks POSIX directory uid/mode. Adapt only that native host fact.
  const stat = fs.stat;
  if (process.platform === 'win32') {
    t.mock.method(fs, 'stat', async (...args) => {
      const result = await stat(...args);
      if (String(args[0]) === directory) return new Proxy(result, { get(target, key) {
        if (key === 'mode') return 0o40700;
        if (key === 'uid') return process.getuid();
        const value = Reflect.get(target, key); return typeof value === 'function' ? value.bind(target) : value;
      } });
      return result;
    });
    syncBuiltinESMExports();
  }
  let cleanup;
  const applyContext = { tools, get: name => ctx.get(name), effect: factory => { cleanup = factory(); } };
  t.after(async () => {
    if (cleanup) await cleanup();
    await ctx.fiber.dispose();
    process._linkedBinding = originalBinding;
    if (originalGetuid) process.getuid = originalGetuid; else delete process.getuid;
    t.mock.restoreAll(); syncBuiltinESMExports();
    await fs.rm(directory, { recursive: true, force: true });
  });
  await plugin.apply(applyContext, { directory, runId });
  const endpoint = JSON.parse(await fs.readFile(join(directory, 'endpoint.json'), 'utf8'));
  const post = async (route, args = {}, credential = token) => {
    const response = await fetch(endpoint.baseUrl + route, { method: 'POST',
      headers: { authorization: `Bearer ${credential}`, 'content-type': 'application/json' },
      body: JSON.stringify({ runId, ...args }) });
    return { status: response.status, value: await response.json() };
  };
  return { tools, post, directory, dispose: async () => { const fn = cleanup; cleanup = undefined; await fn(); } };
}

async function settle(fixture, name, args, text, isError = false) {
  const definition = fixture.tools.get(name);
  assert.equal(typeof definition.execute, 'function');
  const pending = definition.execute(args, execution());
  // Attach immediately: native /result can reject before its HTTP ack is read.
  pending.catch(() => {});
  const claimed = (await fixture.post('/claim')).value.request;
  assert.ok(claimed, name);
  assert.deepEqual(claimed.owner, { sessionId: 'synthetic-session', callId: 'synthetic-call' });
  assert.equal((await fixture.post('/begin', { id: claimed.id })).status, 200);
  assert.equal((await fixture.post('/result', { id: claimed.id, text, isError })).status, 200);
  return pending;
}

test('real alpha2 MCP definitions register every current iOS tool and dispose exactly', async t => {
  const f = await fixture(t);
  const expected = [];
  for (const [directory, namespace] of [['phone', 'phone'], ['browser', 'browser'], ['system', 'system'], ['root', 'root']]) {
    const catalog = JSON.parse(await fs.readFile(new URL(`${directory}/catalog.json`, ios)));
    expected.push(...catalog.map(tool => `mcp__${namespace}__${tool.name}`));
  }
  assert.deepEqual(f.tools.definitions().map(tool => tool.name).sort(), expected.sort());
  for (const definition of f.tools.definitions()) {
    assert.equal(typeof definition.output.render, 'function');
    assert.equal(definition.output.schema.type, 'object');
  }
  await f.dispose();
  assert.equal(f.tools.definitions().length, 0);
  await assert.rejects(fs.stat(join(f.directory, 'endpoint.json')), { code: 'ENOENT' });
});

test('real alpha2 executor preserves phone and root results and session/call ownership', async t => {
  const f = await fixture(t);
  const phone = await settle(f, 'mcp__phone__notify', { title: 'Synthetic', text: 'message' }, 'delivered');
  assert.equal(phone.content[0].text, 'delivered');
  const system = await settle(f, 'mcp__system__location_current', {}, JSON.stringify({
    latitude: 1, longitude: 2, horizontal_accuracy_m: 5, accuracy_authorization: 'reduced', timestamp: '2026-11-28T04:00:00.000Z',
  }));
  assert.equal(JSON.parse(system.content[0].text).trust, 'untrusted-native-content');
  const root = await settle(f, 'mcp__root__probe', {}, JSON.stringify({ available: false, appUid: 501, elevated: false }));
  assert.deepEqual(JSON.parse(root.content[0].text), {
    data: { available: false, appUid: 501, elevated: false }, trust: 'untrusted-device-content',
  });
});

test('alpha2 MCP isError becomes execution failure, including root nonzero exit', async t => {
  const f = await fixture(t);
  await assert.rejects(settle(f, 'mcp__root__exec', { executable: '/usr/bin/false', argv: [], cwd: '/' },
    JSON.stringify({ exitCode: 1, signal: 0, timedOut: false, outputBase64: '', truncated: false })), /exitCode/);
  await assert.rejects(settle(f, 'mcp__root__probe', {}, 'ios_root_pairing_required', true), /pairing_required/);
});

test('alpha2 execution cancellation and missing owner never obtain a native result', async t => {
  const f = await fixture(t);
  const controller = new AbortController();
  const pending = f.tools.get('mcp__root__probe').execute({}, execution(controller.signal));
  const rejected = assert.rejects(pending, /ERR_IOS_PHONE_CANCELLED/);
  const claimed = (await f.post('/claim')).value.request;
  controller.abort(); await rejected;
  assert.equal((await f.post('/begin', { id: claimed.id })).status, 410);
  await assert.rejects(f.tools.get('mcp__root__probe').execute({}, { signal: new AbortController().signal, callId: 'orphan' }), /ERR_IOS_PHONE_OWNER/);
});

test.after(() => hooks.deregister());
