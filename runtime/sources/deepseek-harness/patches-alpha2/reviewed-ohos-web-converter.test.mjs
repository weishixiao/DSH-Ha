// Real staged Web formatter and real Turndown/GFM/DOM code. No HTTP requests.
// The load hook adds counters to the original converter, without replacing it.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { registerHooks } from 'node:module';
const moduleUrl = process.env.REVIEWED_OHOS_MODULE;
assert(moduleUrl, 'REVIEWED_OHOS_MODULE is required');
const key = Symbol.for('dsh.reviewed.web.converter');
const state = { constructs: 0, conversions: 0, rules: [], loaded: new Set() };
globalThis[key] = state;
const hook = registerHooks({ load(url, context, next) {
  const result = next(url, context);
  const match = /\/node_modules\/(turndown|@mixmark-io\/domino|@joplin\/turndown-plugin-gfm)\//.exec(url);
  if (match) state.loaded.add(match[1]);
  if (!/\/node_modules\/turndown\//.test(url)) return result;
  let text = result.source == null ? readFileSync(fileURLToPath(url), 'utf8') : Buffer.from(result.source).toString();
  // Turndown may load helper files: instrument only its constructor-owning file.
  if (!text.includes('function TurndownService(options) {')) return result;
  const insert = (needle, body) => {
    assert.equal(text.split(needle).length - 1, 1, 'converter instrumentation anchor: ' + needle);
    text = text.replace(needle, needle + body);
  };
  const counter = 'globalThis[Symbol.for("dsh.reviewed.web.converter")]';
  insert('function TurndownService(options) {', `\n${counter}.constructs++;`);
  insert('  turndown: function (input) {', `\n${counter}.conversions++;`);
  insert('  addRule: function (key, rule) {', `\n${counter}.rules.push(key);`);
  return { ...result, source: text };
} });
test.after(() => { hook.deregister(); delete globalThis[key]; });
const { formatFetchOutput, fetchMetaFromValue } = await import(moduleUrl);
const response = (kind, content) => Object.freeze({ url: 'https://fixture.invalid/', statusCode: 200,
  body: Object.freeze({ kind, content }), truncated: false });

test('text and depth-rejected HTML stay lazy; first HTML initializes all converter rules once', () => {
  assert.equal(state.constructs, 0);
  assert.equal(state.loaded.size, 0, 'module import alone loads no converter');
  assert.match(formatFetchOutput(response('text', '<b>literal 中文🙂</b>'), 4096), /<b>literal 中文🙂<\/b>/);
  const deep = '<div>'.repeat(513) + 'hidden' + '</div>'.repeat(513);
  assert.match(formatFetchOutput(response('html', deep), 20000), /HTML content omitted/);
  assert.equal(state.loaded.size, 0);
  assert.equal(state.constructs, 0);
  assert.match(formatFetchOutput(response('html', '<h1>标题</h1>'), 4096), /# 标题/);
  assert.deepEqual([...state.loaded].sort(), ['@joplin/turndown-plugin-gfm', '@mixmark-io/domino', 'turndown']);
  assert.equal(state.constructs, 1);
  for (const name of ['removeNonVisibleContent', 'tableCellWithoutSpanExpansion', 'tableRowWithoutSpanExpansion']) {
    assert.equal(state.rules.filter(rule => rule === name).length, 1, name);
  }
});

test('shared converter preserves visible/GFM/table behavior across independent HTML values', () => {
  const constructs = state.constructs;
  const html = '<p>Visible <strong>bold</strong> <del>old</del></p>'
    + '<script>SECRET_SCRIPT</script><span hidden>SECRET_HIDDEN</span><p style="display:none !important">SECRET_STYLE</p>';
  const text = formatFetchOutput(response('html', html), 4096);
  assert.match(text, /Visible \*\*bold\*\* ~~old~~/);
  assert.doesNotMatch(text, /SECRET_SCRIPT|SECRET_HIDDEN|SECRET_STYLE/);
  const table = '<table><thead><tr><th align="left">A|B</th><th align="right">C</th></tr></thead>'
    + '<tbody><tr><td rowspan="999999">one<br>two</td><td colspan="999999">x</td></tr></tbody></table>';
  const rendered = formatFetchOutput(response('html', table), 4096);
  assert.match(rendered, /A\\\|B/);
  assert.match(rendered, /:---/);
  assert.match(rendered, /---:/);
  // Turndown's hard-break spaces survive the table rule's newline-to-<br> conversion.
  assert.match(rendered, /one(?: {2})?<br>two/);
  assert(rendered.length < 4096, 'huge span attributes do not expand table output');
  assert.equal(state.constructs, constructs);
  assert.equal(state.constructs, 1);
});

test('frozen result render/meta share one conversion and repeated HTML reuses initialization', () => {
  const value = response('html', '<h2>Cache🙂</h2><p>content</p>');
  const before = state.conversions;
  const text = formatFetchOutput(value, 4096);
  const meta = fetchMetaFromValue(value, 4096);
  assert.equal(formatFetchOutput(value, 4096), text);
  assert.equal(meta.truncated, false);
  assert.equal(state.conversions, before + 1);
  assert.match(text, /## Cache🙂/);
  formatFetchOutput(response('html', '<p>another result</p>'), 4096);
  assert.equal(state.conversions, before + 2);
  assert.equal(state.constructs, 1);
  const capped = response('text', 'a'.repeat(1000));
  assert.equal(formatFetchOutput(capped, 256).length <= 256, true);
  assert.equal(fetchMetaFromValue(capped, 256).truncated, true);
});
