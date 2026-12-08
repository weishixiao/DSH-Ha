// Public dsh-tools API, preserving the original keyword-types test contract.
// Module import precedes instrumentation so one module-level table allocation is allowed.
import assert from 'node:assert/strict';
import test from 'node:test';
const moduleUrl = process.env.REVIEWED_SCHEMA_INDEX;
const expected = Number(process.env.REVIEWED_SCHEMA_ENTRIES);
assert(moduleUrl && [0, 1].includes(expected), 'validator index and expected call count required');
const { assertSupportedJsonSchema } = await import(moduleUrl);
test('public scalar schema validation reuses keyword rules and preserves misplaced-items diagnostic', t => {
  const entries = t.mock.method(Object, 'entries');
  assertSupportedJsonSchema({ type: 'integer', enum: [1, 2], const: 1 });
  const measured = entries.mock.callCount();
  assert.equal(measured, expected);
  assert.throws(() => assertSupportedJsonSchema({ type: 'integer', items: {} }), error =>
    error.violations.includes('schema.items is not supported on type "integer"'));
  console.log('# REVIEWED_SCHEMA_MEASURE ' + JSON.stringify({ entriesCalls: measured,
    diagnostic: 'schema.items is not supported on type "integer"' }));
});
