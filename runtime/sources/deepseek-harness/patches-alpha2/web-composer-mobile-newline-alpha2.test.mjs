// Parse the shipped bundle and execute its actual Enter callback in a fixture.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import test from 'node:test';
import vm from 'node:vm';
assert(process.env.DSH_PREFIX && process.env.CONVERSATION_MODULE, 'Set DSH_PREFIX and CONVERSATION_MODULE');
const require = createRequire(join(process.env.DSH_PREFIX, 'package.json'));
const {parse} = require('acorn');
const {simple} = require('acorn-walk');
const source = readFileSync(process.env.CONVERSATION_MODULE, 'utf8');
const ast = parse(source, {ecmaVersion: 'latest', sourceType: 'module'});
let keymap;
simple(ast, {FunctionDeclaration(node) {
  if (node.id.name === 'registerComposerKeymap') keymap = node;
}});
assert(keymap, 'actual composer keymap must exist');
const callbacks = [];
simple(keymap, {CallExpression(node) {
  if (node.callee.type !== 'MemberExpression' || node.callee.property.name !== 'registerCommand') return;
  const callback = node.arguments[1];
  if (callback?.type === 'ArrowFunctionExpression' && source.slice(callback.start, callback.end).includes('handlers.canSubmit()')) callbacks.push(callback);
}});
assert.equal(callbacks.length, 1, 'exactly one Enter submission callback');
const callbackSource = source.slice(callbacks[0].start, callbacks[0].end);

function fixture({mobile = false, composing = false, arbitrate = 'pass', canSubmit = true} = {}) {
  const state = {prevented: 0, submitted: []};
  const callback = vm.runInNewContext('(' + callbackSource + ')', {
    _deepseek_ai_dsh_client_ui_primitives: {isMobileDevice: () => mobile},
    isComposingEvent: () => composing, recentlyComposing: () => composing,
    handlers: {arbitrate: () => arbitrate, canSubmit: () => canSubmit, submit: value => state.submitted.push(value)},
  });
  const event = overrides => ({ctrlKey: false, metaKey: false, altKey: false, shiftKey: false,
    repeat: false, getModifierState: () => false, preventDefault: () => state.prevented++, ...overrides});
  return {state, run: overrides => callback(event(overrides))};
}

test('plain mobile Enter follows Lexical newline without preventing input or submitting', () => {
  const f = fixture({mobile: true}); assert.equal(f.run(), false);
  assert.equal(f.state.prevented, 0); assert.deepEqual(f.state.submitted, []);
});
for (const key of ['ctrlKey', 'metaKey']) test(`mobile ${key}+Enter keeps accelerated submit`, () => {
  const f = fixture({mobile: true}); assert.equal(f.run({[key]: true}), true);
  assert.equal(f.state.prevented, 1); assert.deepEqual(f.state.submitted, [true]);
});
test('desktop plain Enter submits normally', () => {
  const f = fixture(); assert.equal(f.run(), true);
  assert.equal(f.state.prevented, 1); assert.deepEqual(f.state.submitted, [false]);
});
test('popup arbitration still runs before the mobile newline route', () => {
  const f = fixture({mobile: true, arbitrate: 'consumed'}); assert.equal(f.run(), true);
  assert.equal(f.state.prevented, 1); assert.deepEqual(f.state.submitted, []);
});
test('IME composition and Shift+Enter preserve upstream handling', () => {
  const ime = fixture({mobile: true, composing: true}); assert.equal(ime.run(), true);
  assert.equal(ime.state.prevented, 0); assert.deepEqual(ime.state.submitted, []);
  const shifted = fixture(); assert.equal(shifted.run({shiftKey: true}), false);
  assert.equal(shifted.state.prevented, 0);
});
test('desktop key repeat and unavailable submit never submit', () => {
  const repeat = fixture(); assert.equal(repeat.run({repeat: true}), true); assert.deepEqual(repeat.state.submitted, []);
  const blocked = fixture({canSubmit: false}); assert.equal(blocked.run(), true); assert.deepEqual(blocked.state.submitted, []);
});
