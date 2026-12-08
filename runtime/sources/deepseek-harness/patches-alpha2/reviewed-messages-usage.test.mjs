// Strict behavioral verification for messages-usage-evidence: the usage LEDGER
// consumption chain (createUsage → observe → days values) must see the reported
// evidence, not just the adapter chunks. Drives the real adapter + real bridge.
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import test from 'node:test';
import { pathToFileURL } from 'node:url';

if (!process.env.DSH_PREFIX) throw new Error('Set DSH_PREFIX to the patched private prefix');
const prefix = resolve(process.env.DSH_PREFIX);
const load = name => import(pathToFileURL(join(prefix, 'node_modules/@deepseek-ai', name, 'lib/index.js')).href);
const [{ DeepSeekAdapter, DeepSeekFileStore, DeepSeekUploadIndex, resolveAdapterOptions },
  { createUserMessage, BlockAssembler }, { createUsage }] = await Promise.all([
  load('dsh-llm-deepseek'), load('dsh-llm'),
  import('../../../bridge/dsh-go-bridge/lib/usage.js'),
]);
const model = 'ledger-fixture';

async function fixture(t, wireUsage) {
  const directory = await mkdtemp(join(tmpdir(), 'dsh-ledger-'));
  const server = createServer((request, response) => {
    response.writeHead(200, { 'content-type': 'text/event-stream' });
    const events = [
      { type: 'message_start', message: { id: 'm', type: 'message', role: 'assistant', model,
        content: [], stop_reason: null, stop_sequence: null,
        usage: { input_tokens: 100, output_tokens: 0, cache_read_input_tokens: 64, cache_creation_input_tokens: 0 } } },
      { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } },
      { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: 'Hello' } },
      { type: 'content_block_stop', index: 0 },
      { type: 'message_delta', delta: { stop_reason: 'end_turn', stop_sequence: null },
        usage: { output_tokens: 12, cache_read_input_tokens: 64 } },
      { type: 'message_stop' },
    ];
    if (wireUsage === false) { events[0].message.usage = undefined; events[4].usage = undefined; }
    response.end(events.map(e => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join(''));
  });
  t.after(async () => {
    if (server.listening) {
      const closed = new Promise((done, reject) => server.close(error => error ? reject(error) : done()));
      server.closeAllConnections();
      await closed;
    }
    await rm(directory, { recursive: true, force: true });
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const options = resolveAdapterOptions({
    baseURL: `http://127.0.0.1:${server.address().port}/anthropic`,
    thinking: 'disabled', maxTokens: 128, defaultContextWindow: 8192, streamIdleTimeoutMs: 5000,
    models: [{ id: model, inputModalities: ['text'], maxTokens: 128, contextWindow: 8192 }],
  });
  const files = new DeepSeekFileStore({ index: new DeepSeekUploadIndex(join(directory, 'files-v3.json')) });
  const adapter = new DeepSeekAdapter({
    options: () => options,
    resolveFiles: () => files,
    resolveAuth: async () => ({ headers: { authorization: 'Bearer synthetic' } }),
    prepareExtensions: async () => ({ fields: {}, accept: async () => {} }),
    resolveUserId: () => 'ledger-user',
  });
  const chunks = [];
  return {
    chunks,
    async consume() {
      for await (const chunk of adapter.stream({
        provider: 'ledger-fixture', model,
        messages: [createUserMessage({ source: { kind: 'user' }, content: [{ type: 'text', text: 'hi' }] })],
      })) chunks.push(chunk);
    },
  };
}

test('usage ledger sees the reported wire evidence through the full chain', { timeout: 10000 }, async t => {
  const f = await fixture(t, true);
  await f.consume();
  const usageChunks = f.chunks.filter(c => c.type === 'usage');
  assert.ok(usageChunks.length >= 2, 'incremental usage chunks');
  assert.deepEqual(usageChunks[0].usage.reported, { inputTokens: 100, cacheReadTokens: 64, cacheWriteTokens: 0 });
  assert.deepEqual(usageChunks.at(-1).usage.reported, { inputTokens: 100, outputTokens: 12, cacheReadTokens: 64, cacheWriteTokens: 0 });
  const assembler = new BlockAssembler();
  for (const chunk of f.chunks) assembler.push(chunk);
  assert.deepEqual(assembler.blocks(), [{type:'text',text:'Hello'}]);
  assert.deepEqual(assembler.usage.reported, usageChunks.at(-1).usage.reported);
  // ledger consumption: createUsage → observe → pull
  const ledger = createUsage(() => Date.parse('2026-12-01T00:00:00Z'));
  ledger.pull(true);
  ledger.observe({ type: 'assistant/message', data: { usage: assembler.usage } });
  const day = ledger.pull(true).days['2026-12-01'];
  assert.deepEqual(day.values, [164, 12, 164, 12, 100, 64, 0, 1, 0, 0], 'ledger day values from reported evidence');
});

test('without wire usage the ledger sees zeros, not fabricated evidence', { timeout: 10000 }, async t => {
  const f = await fixture(t, false);
  await f.consume();
  const usageChunks = f.chunks.filter(c => c.type === 'usage');
  assert.equal(usageChunks.length, 1, 'only final usage chunk');
  assert.deepEqual(usageChunks[0].usage.reported, {});
  const ledger = createUsage(() => Date.parse('2026-12-01T00:00:00Z'));
  ledger.pull(true);
  ledger.observe({ type: 'assistant/message', data: { usage: usageChunks[0].usage } });
  const day = ledger.pull(true).days['2026-12-01'];
  assert.deepEqual(day.values, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0], 'ledger sees zeros without wire usage');
});
