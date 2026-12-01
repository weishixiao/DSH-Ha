// Actual public dsh-tools APIs; probes restore global intrinsics in finally.
import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
const which = process.env.REVIEWED_SCHEMA_CASE;
assert(['intrinsic-source', 'rule-pair-fields', 'local-intrinsic-identity'].includes(which));
const tools = await import(process.env.REVIEWED_SCHEMA_INDEX);

test('public JSON schema semantics preserve local/foreign plain values and reject decorations/prototypes', () => {
  tools.assertSupportedJsonSchema({ type: 'integer', enum: [1, 2], const: 1 });
  const foreign = vm.runInNewContext('(' + JSON.stringify({ type: 'array', items: { type: 'integer' } }) + ')');
  tools.assertSupportedJsonSchema(foreign);
  assert.equal(tools.isPlainJsonArray(vm.runInNewContext('[1,2]')), true);
  assert.equal(tools.isPlainJsonRecord(vm.runInNewContext('({value:1})')), true);
  assert.equal(tools.isPlainJsonArray(Object.assign([1], { extra: true })), false);
  assert.equal(tools.isPlainJsonArray([, 1]), false);
  assert.equal(tools.isPlainJsonRecord(new (class Custom {})()), false);
  assert.throws(() => tools.assertSupportedJsonSchema(Object.assign(Object.create({ custom: true }), { type: 'string' })));
  assert.throws(() => tools.assertSupportedJsonSchema({ type: 'integer', items: {} }), error =>
    error.violations.includes('schema.items is not supported on type "integer"'));
});

if (which === 'rule-pair-fields') test('keyword pair binding does not invoke the inner pair iterator', () => {
  const original = Array.prototype[Symbol.iterator];
  let calls = 0;
  Array.prototype[Symbol.iterator] = function () {
    if (this.length === 2 && this[0] === 'properties' && Array.isArray(this[1])) calls++;
    return original.call(this);
  };
  try { tools.assertSupportedJsonSchema({ type: 'integer', enum: [1, 2], const: 1 }); }
  finally { Array.prototype[Symbol.iterator] = original; }
  console.log('# REVIEWED_INTRINSIC_MEASURE ' + JSON.stringify({ kind: 'pair-iterator', calls }));
  assert.equal(calls, 0);
});

if (which === 'local-intrinsic-identity') test('local intrinsic identity avoids native source reflection', () => {
  const original = Function.prototype.toString;
  let calls = 0;
  Function.prototype.toString = function () { calls++; return original.call(this); };
  try { tools.assertSupportedJsonSchema({ type: 'array', items: { type: 'integer' } }); }
  finally { Function.prototype.toString = original; }
  console.log('# REVIEWED_INTRINSIC_MEASURE ' + JSON.stringify({ kind: 'function-source', calls }));
  assert.equal(calls, 0);
  tools.assertSupportedJsonSchema(vm.runInNewContext('(' + JSON.stringify({ type: 'array', items: { type: 'integer' } }) + ')'));
});
