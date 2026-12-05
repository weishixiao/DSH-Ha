// Direct alpha.2 textOnlyContext proof; module export is supplied only in memory.
import assert from 'node:assert/strict';
import test from 'node:test';
const { textOnlyContext } = globalThis.__reviewedLlmSmall;
assert.equal(typeof textOnlyContext, 'function');

test('text preabort preserves the reason before touching messages', () => {
  const controller = new AbortController();
  const reason = new Error('reviewed text preabort');
  controller.abort(reason);
  let reads = 0;
  const options = {
    signal: controller.signal,
    get messages() { reads++; return [{ role: 'user', content: [{ type: 'text', text: 'hello' }] }]; },
    tools: [],
  };
  assert.throws(() => textOnlyContext(options, true, () => {}, new Map()), error => error === reason);
  assert.equal(reads, 0);
});

test('text live conversion preserves structured text', () => {
  const history = [{ role: 'user', content: [{ type: 'text', text: 'hello' }] }];
  const before = structuredClone(history);
  const converted = textOnlyContext({
    signal: new AbortController().signal, messages: history, tools: [],
  }, true, () => {}, new Map());
  assert.deepEqual(converted.messages[0].content, [{ type: 'text', text: 'hello' }]);
  assert.deepEqual(history, before);
});
