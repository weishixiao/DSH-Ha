// Public SDK payload matrix, not detectCompat extraction or provider traffic.
import assert from 'node:assert/strict';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import test from 'node:test';
const prefix = process.env.DSH_TEST_PREFIX ?? process.env.DSH_PREFIX;
assert(prefix, 'explicit reviewed prefix required');
const { stream } = await import(pathToFileURL(resolve(prefix, 'node_modules/@earendil-works/pi-ai/dist/api/openai-completions.js')));
const root = 'https://dashscope.aliyuncs.com/compatible-mode/v1';
const cases = [
  ['cross exact HTTPS default port', 'openai', root, undefined, 'system'],
  ['cross trailing slash', 'openai', root + '/', undefined, 'system'],
  ['cross intl host', 'openai', 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1', undefined, 'system'],
  ['cross hongkong host', 'openai', 'https://cn-hongkong.dashscope.aliyuncs.com/compatible-mode/v1', undefined, 'system'],
  ['cross qianwen maas', 'openai', 'https://maas.qianwenaiapi.com/compatible-mode/v1', undefined, 'system'],
  ['cross cn-beijing qianwen', 'openai', 'https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1', undefined, 'system'],
  ['cross anchored workspace', 'openai', 'https://sample-workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1', undefined, 'system'],
  ['boundary HTTP protocol', 'openai', root.replace('https:', 'http:'), undefined, 'developer'],
  ['boundary nondefault port', 'openai', 'https://dashscope.aliyuncs.com:8443/compatible-mode/v1', undefined, 'developer'],
  ['boundary lookalike host', 'openai', 'https://evil-dashscope.aliyuncs.com.evil.example/compatible-mode/v1', undefined, 'developer'],
  ['boundary query carries host and path', 'openai', 'https://example.com/?next=' + root, undefined, 'developer'],
  ['boundary pathname v10 suffix', 'openai', 'https://dashscope.aliyuncs.com/compatible-mode/v10', undefined, 'developer'],
  ['boundary v10 path prefix', 'openai', 'https://dashscope.aliyuncs.com/v10/compatible-mode/v1', undefined, 'developer'],
  ['boundary other path prefix', 'openai', 'https://dashscope.aliyuncs.com/foo/compatible-mode/v1', undefined, 'developer'],
  ['explicit compat true wins', 'openai', root, { supportsDeveloperRole: true }, 'developer'],
  ['explicit compat false wins', 'openai', root, { supportsDeveloperRole: false }, 'system'],
  ['upstream OpenAI unchanged', 'openai', 'https://api.openai.com/v1', undefined, 'developer'],
  ['upstream custom nonDashScope unchanged', 'custom', 'https://api.example-internal.corp/v1', undefined, 'system'],
];
for (const [name, provider, baseUrl, compat, role] of cases) {
  test('DashScope payload matrix: ' + name, async () => {
    const captures = [];
    const result = await stream({
      id: 'synthetic-dashscope-capture-model', name: 'Request capture only',
      api: 'openai-completions', provider, baseUrl, input: ['text'], reasoning: true,
      contextWindow: 8192, maxTokens: 1024,
      cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 }, ...(compat ? { compat } : {}),
    }, { messages: [
      { role: 'system', content: 'Keep the instruction text unchanged.', timestamp: 0 },
      { role: 'user', content: 'Capture only.', timestamp: 0 },
    ] }, {
      apiKey: 'synthetic-not-a-real-key', maxRetries: 0, maxTokens: 16, reasoningEffort: 'medium',
      fetch: async (input, init) => {
        const request = new Request(input, init);
        captures.push({ method: request.method, url: request.url, body: await request.json() });
        return new Response(JSON.stringify({ error: { message: 'controlled transport capture', type: 'invalid_request_error' } }),
          { status: 400, headers: { 'content-type': 'application/json' } });
      },
    }).result();
    assert.equal(result.stopReason, 'error');
    assert.equal(captures.length, 1);
    assert.equal(captures[0].method, 'POST');
    assert.equal(new URL(captures[0].url).origin, new URL(baseUrl).origin);
    assert.equal(new URL(captures[0].url).pathname, new URL(baseUrl).pathname.replace(/\/$/, '') + '/chat/completions');
    assert.equal(captures[0].body.messages[0].role, role, 'instruction role boundary');
    assert.deepEqual(captures[0].body, {
      model: 'synthetic-dashscope-capture-model',
      messages: [{ role, content: 'Keep the instruction text unchanged.' }, { role: 'user', content: 'Capture only.' }],
      stream: true, stream_options: { include_usage: true }, store: false,
      max_completion_tokens: 16, reasoning_effort: 'medium',
    });
  });
}
