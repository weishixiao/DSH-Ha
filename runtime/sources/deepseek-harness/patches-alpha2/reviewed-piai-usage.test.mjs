// Adapted behavioral regression for piai-usage-evidence on alpha.2:
// The rc.1 patch threaded usage evidence through pi-ai's onProviderStreamEvent
// hook; alpha.2's streamSimple has no such hook, so the port wraps the provider
// iterator instead. This drives the real PiAiAdapter over loopback SSE and
// asserts usage chunks carry the reported evidence plus a stop finish.
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import test from 'node:test';
import { pathToFileURL } from 'node:url';
import { createUsage } from '../../../bridge/dsh-go-bridge/lib/usage.js';

if (!process.env.DSH_PREFIX) throw new Error('Set DSH_PREFIX to the patched private prefix');
const prefix = resolve(process.env.DSH_PREFIX);
const load = name => import(pathToFileURL(join(prefix, 'node_modules/@deepseek-ai', name, 'lib/index.js')).href);
const { Context } = await load('cordis');
const { LlmRuntime, BlockAssembler } = await load('dsh-llm');
const { Config, apply, PiAiAdapter } = await load('dsh-llm-pi-ai');
const model = 'usage-evidence-fixture';
const baseURL = 'http://127.0.0.1:0/v1';

function sse(payload) {
  return payload.map(chunk => `data: ${JSON.stringify(chunk)}\n\n`).join('') + 'data: [DONE]\n\n';
}

async function fixture(t, wireUsage = { prompt_tokens: 100, completion_tokens: 12, total_tokens: 112, prompt_tokens_details: { cached_tokens: 40 } }) {
  const chunks = [];
  const server = createServer((request, response) => {
    response.writeHead(200, { 'content-type': 'text/event-stream' });
    response.end(sse([
      { id: 'chatcmpl-fixture', object: 'chat.completion.chunk', created: 0, model,
        choices: [{ index: 0, delta: { role: 'assistant', content: 'Hello' }, finish_reason: null }] },
      { id: 'chatcmpl-fixture', object: 'chat.completion.chunk', created: 0, model,
        choices: [{ index: 0, delta: {}, finish_reason: 'stop' }],
        usage: wireUsage },
    ]));
  });
  t.after(async () => {
    if (server.listening) {
      const closed = new Promise((done, reject) => server.close(error => error ? reject(error) : done()));
      server.closeAllConnections();
      await closed;
    }
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const ctx = new Context();
  t.after(() => ctx.fiber.dispose());
  let adapter;
  apply({
    fiber: { entry: { options: { id: 'llm-pi-ai' } } }, inject() {}, on() {},
    get: name => name === 'credentials' ? {
      resolve: async () => ({ value: 'synthetic-not-a-real-key' }), readRecord: async () => undefined,
    } : undefined,
    waterfall: (_name, _request, headers) => headers,
    llm: {
      registerAdapter(_routes, value) { adapter = value; return { replace() {} }; },
      registerConfigurableProviders: () => ({ replace() {} }), registerModelDiscovery() {},
    },
    logger: { warn() {}, error() {} },
  }, Config({ providers: { 'usage-evidence-fixture': {
    apiKeyEnv: 'SYNTHETIC_TEST_API_KEY', api: 'openai-completions',
    baseURL: `http://127.0.0.1:${server.address().port}/v1`,
    models: [{ id: model, input: ['text'], contextWindow: 8192, maxTokens: 64 }],
  } } }));
  assert(adapter, 'adapter registered');
  return {
    chunks,
    async consume() {
      for await (const chunk of adapter.stream({
        provider: 'usage-evidence-fixture', model,
        messages: [{ role: 'user', content: [{ type: 'text', text: 'hi' }] }],
      })) chunks.push(chunk);
    },
  };
}

test('usage chunks carry reported evidence and the stream finishes stop', { timeout: 10000 }, async t => {
  const f = await fixture(t);
  await f.consume();
  const usageChunks = f.chunks.filter(chunk => chunk.type === 'usage');
  assert.ok(usageChunks.length >= 1, 'a usage chunk exists');
  for (const chunk of usageChunks) {
    assert.equal(typeof chunk.usage.reported, 'object', 'every usage chunk carries reported evidence');
    assert.equal(chunk.usage.reported !== null, true);
  }
  const assembler = new BlockAssembler();
  for (const chunk of f.chunks) assembler.push(chunk);
  assert.deepEqual(assembler.blocks(), [{type:'text',text:'Hello'}]);
  assert.deepEqual(assembler.usage.reported, {inputTokens:60,outputTokens:12,cacheReadTokens:40,cacheWriteTokens:0});
  const ledger = createUsage(() => Date.parse('2026-12-01T00:00:00Z'));
  ledger.pull(true);ledger.observe({type:'assistant/message',data:{usage:assembler.usage}});
  assert.deepEqual(ledger.pull(true).days['2026-12-01'].values,[100,12,100,12,60,40,0,1,0,0]);
  const finish = f.chunks.at(-1);
  assert.equal(finish.type, 'finish');
  assert.deepEqual(finish.reason, { kind: 'stop' });
  const text = f.chunks.filter(chunk => chunk.type === 'text-delta').map(chunk => chunk.text).join('');
  assert.equal(text, 'Hello');
});

for (const [label, wire, expected, values] of [
  ['explicit zero', {prompt_tokens:0,completion_tokens:0,total_tokens:0},
    {inputTokens:0,outputTokens:0,cacheReadTokens:0,cacheWriteTokens:0}, [0,0,0,0,0,0,0,1,0,0]],
  ['absent usage', null, {}, [0,0,0,0,0,0,0,0,0,0]],
]) test(`real OpenAI stream ${label} preserves evidence presence through assembler and ledger`, {timeout:10000}, async t => {
  const f = await fixture(t, wire);
  await f.consume();
  const assembler = new BlockAssembler();
  for (const chunk of f.chunks) assembler.push(chunk);
  assert.deepEqual(assembler.usage.reported, expected);
  assert.deepEqual(assembler.blocks(), [{type:'text',text:'Hello'}]);
  assert.equal(assembler.finish.kind, 'stop');
  const ledger=createUsage(()=>Date.parse('2026-12-01T00:00:00Z'));ledger.pull(true);
  ledger.observe({type:'assistant/message',data:{usage:assembler.usage}});
  assert.deepEqual(ledger.pull(true).days['2026-12-01'].values,values);
});
