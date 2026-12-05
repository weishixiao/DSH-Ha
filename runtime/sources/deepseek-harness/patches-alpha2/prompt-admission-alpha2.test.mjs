import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import test from 'node:test';

// Read-only inputs: the verified, still-broken chain and (optionally) pristine alpha2.
assert.ok(process.env.DSH_PREFIX, 'Set DSH_PREFIX to the verified broken alpha2 prefix');
const target = 'node_modules/@deepseek-ai/dsh-api-session-controller/lib/index.js';
const readText = path => readFileSync(path, 'utf8').replace(/\r\n/g, '\n');
const broken = readText(join(process.env.DSH_PREFIX, target));
const legacyPatch = readText(new URL('../../../patches/zzzzzzzzz-prompt-admission.diff', import.meta.url));
const candidate = readText(new URL('./prompt-admission-alpha2.diff', import.meta.url));

// Apply the actual unified hunk in memory; require unique exact context.
function applyHunk(source, patch) {
  const lines = patch.trimEnd().split('\n').slice(3);
  const before = lines.filter(line => line[0] !== '+').map(line => line.slice(1)).join('\n') + '\n';
  const after = lines.filter(line => line[0] !== '-').map(line => line.slice(1)).join('\n') + '\n';
  assert.equal(source.split(before).length, 2, 'patch context must match exactly once');
  return source.replace(before, after);
}
const additions = legacyPatch.split('\n').filter(line => line.startsWith('+') && !line.startsWith('+++')).map(line => line.slice(1)).join('\n') + '\n';
assert.equal(broken.split(additions).length, 2, 'verified prefix must contain the broken admission guard');
const beforeAdmission = broken.replace(additions, '');
const fixed = applyHunk(beforeAdmission, candidate);
assert.equal(fixed, broken.replace('if (hasPromptRequest(agent, request.requestId))', 'if (this.hasPromptRequest(agent.session, request.requestId))'));

// Execute upstream prompt/receipt methods and emitted disposal helpers verbatim.
// Only host boundaries are fixtures; no rewritten prompt implementation is tested.
function methods(source, dependencies) {
  const helpers = source.slice(source.indexOf('var __addDisposableResource$5 ='), source.indexOf('/**\n* Whether prompt content'));
  const prompt = source.slice(source.indexOf('\tasync prompt(request, source) {'), source.indexOf('\n\t/** Recover first input acceptance'));
  const receipt = source.slice(source.indexOf('\thasPromptRequest(session, requestId) {'), source.indexOf('\n\tasync requireModel('));
  assert.ok(helpers && prompt && receipt);
  return Function(...Object.keys(dependencies), `${helpers}\nreturn {${prompt},\n${receipt}};`)(...Object.values(dependencies));
}
class RemoteError extends Error {
  constructor(code, message, data) { super(message); this.code = code; this.data = data; }
}
class AttachmentError extends Error {}
function fixture(source, options = {}) {
  const events = [];
  const session = {seq: 0, inheritedEventCount: 0, snapshotEvents(offset) { return events.slice(offset); }};
  const calls = {bind: 0, commit: 0, dispose: 0, followup: 0, steer: 0, checks: 0, serialized: 0};
  function record(message) { events.push({type: 'user/message', seq: session.seq++, data: {...message, id: `m${session.seq}`}}); }
  const agent = {id: 'fixture-session', session, model: {current: () => undefined},
    followup(message) { calls.followup++; record(message); }, steer(message) { calls.steer++; record(message); }};
  const controller = methods(source, {
    RemoteError, AttachmentError, remoteErrorOf: error => error instanceof RemoteError ? error : undefined, SessionLogOffset: n => n,
    resolvePromptFileReceipts: content => ({content, receiptIds: ['fixture-receipt']}),
    createUserMessage: message => { options.onCreate?.({record, message}); return message; },
  });
  const upstreamReceipt = controller.hasPromptRequest;
  controller.promptReceipts = new WeakMap();
  controller.hasPromptRequest = function(actualSession, requestId) {
    assert.equal(this, controller, 'upstream receipt method must keep controller this');
    assert.equal(actualSession, session, 'upstream receipt method requires agent.session');
    calls.checks++;
    return upstreamReceipt.call(this, actualSession, requestId);
  };
  controller.resolveAgent = async () => agent;
  controller.agents = {serializeImageAdmission: async (actual, admit) => { assert.equal(actual, agent); calls.serialized++; return admit(); }};
  controller.ctx = {
    agents: new Map([[agent.id, agent]]),
    attachments: {admitPromptContent: async content => { await options.onAdmit?.({controller, record}); return content; }},
    fileUploads: {bindPrompt(actual, ids, requestId) {
      assert.equal(actual, agent); assert.deepEqual(ids, ['fixture-receipt']); assert.equal(requestId, 'fixture-request'); calls.bind++;
      return {commit() { calls.commit++; }, [Symbol.dispose]() { calls.dispose++; }};
    }},
  };
  const request = {sessionId: agent.id, requestId: 'fixture-request', mode: options.mode ?? 'queue', content: [{type: options.image ? 'image' : 'text', text: 'fixture'}]};
  return {controller, calls, request, source: {kind: 'user', rpcId: request.requestId}};
}

test('current verified chain reproduces the real prompt ReferenceError before receipt binding', async () => {
  const f = fixture(broken);
  await assert.rejects(f.controller.prompt(f.request, f.source), error => {
    assert.equal(error.code, 'session/agent-busy');
    assert.equal(error.data.reason, 'ReferenceError: hasPromptRequest is not defined');
    return true;
  });
  assert.equal(f.calls.bind, 0); assert.equal(f.calls.followup, 0);
});
test('candidate accepts text, binds and commits once, and retry recovers from actual session log', async () => {
  const f = fixture(fixed);
  assert.deepEqual(await f.controller.prompt(f.request, f.source), {accepted: true});
  assert.equal(f.calls.checks, 4, 'includes repaired post-create guard');
  assert.deepEqual(await f.controller.prompt(f.request, f.source), {accepted: true});
  assert.equal(f.calls.bind, 1); assert.equal(f.calls.commit, 1); assert.equal(f.calls.dispose, 1); assert.equal(f.calls.followup, 1);
});
test('candidate accepts steer and serialized image admission', async () => {
  const f = fixture(fixed, {mode: 'steer', image: true});
  assert.deepEqual(await f.controller.prompt(f.request, f.source), {accepted: true});
  assert.equal(f.calls.steer, 1); assert.equal(f.calls.followup, 0); assert.equal(f.calls.serialized, 1); assert.equal(f.calls.commit, 1);
});
test('repaired guard uses upstream receipt cache after a concurrent acceptance during message creation', async () => {
  const f = fixture(fixed, {onCreate({record, message}) { record(message); }});
  assert.deepEqual(await f.controller.prompt(f.request, f.source), {accepted: true});
  assert.equal(f.calls.checks, 4); assert.equal(f.calls.bind, 0); assert.equal(f.calls.followup, 0);
});
test('concurrent acceptance during attachment await remains idempotent', async () => {
  const f = fixture(fixed, {onAdmit({record}) { record({source: {kind: 'retry', rpcId: 'fixture-request'}}); }});
  assert.deepEqual(await f.controller.prompt(f.request, f.source), {accepted: true});
  assert.equal(f.calls.bind, 0); assert.equal(f.calls.followup, 0);
});
test('disposed agent retains session/not-found and never binds uploaded receipts', async () => {
  const f = fixture(fixed, {onAdmit({controller}) { controller.ctx.agents.clear(); }});
  await assert.rejects(f.controller.prompt(f.request, f.source), error => error.code === 'session/not-found');
  assert.equal(f.calls.bind, 0);
});
test('candidate applies to pristine upstream controller with exact context', {skip: !process.env.DSH_PRISTINE}, () => {
  const pristine = readText(join(process.env.DSH_PRISTINE, target));
  const patched = applyHunk(pristine, candidate);
  assert.ok(patched.includes('if (this.hasPromptRequest(agent.session, request.requestId))'));
  assert.ok(!patched.includes('if (hasPromptRequest(agent,'));
});
