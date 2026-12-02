// Independent end-to-end case E: a child that claimed its initial task but was
// interrupted cold before settling must keep the task durably recoverable with
// its ORIGINAL id, re-claimed exactly once on cold resume, and never revived
// after settlement. POSIX only (platform native system flock writer).
// CI selects the original E and the independent durable-admission invariant
// explicitly; each selection must run exactly one test without skipping.
// Syntax validation on Windows is not POSIX recovery evidence.
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { cp, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import test from 'node:test';

if (!process.env.DSH_PREFIX) throw Error('Set DSH_PREFIX to the alpha.2 prefix');
const prefix = process.env.DSH_PREFIX;
const load = name => import(pathToFileURL(join(prefix, 'node_modules/@deepseek-ai', name, 'lib/index.js')));
const { Context } = await load('cordis');
const { SessionStore } = await load('dsh-session');
const { SessionProjectionRegistry } = await load('dsh-session-projection');
const { AgentRegistry } = await load('dsh-agent');
const { AgentLoop } = await load('dsh-agent-loop');
const { LlmRuntime, LlmAdapter, createUserMessage } = await load('dsh-llm');
const { SystemPrompt } = await load('dsh-system-prompt');
const { ToolsService } = await load('dsh-tools');
const NativeExecutor = await load('dsh-tool-executor-native');
const { LocalFileSystem } = await load('dsh-fs-local');
const { WorkingDirectoryService } = await load('dsh-working-directory');
const Jsonl = await load('dsh-session-persistence-jsonl');
const { SubagentRuntime } = await load('dsh-subagent');
const { SessionQueryEngine } = await load('dsh-session-query');
const Spawn = await load('dsh-subagent-spawn-in-process');
const Fork = await load('dsh-subagent-fork-in-process');

const WAIT_MS = 10_000;
class FixtureError extends Error {
  constructor(text) { super('TEAM_RECOVERY_ALPHA2: ' + text); }
}
function deferred() {
  const gate = Promise.withResolvers();
  gate.promise.catch(() => {});
  return gate;
}
async function bounded(promise, label) {
  let timer;
  try {
    return await Promise.race([promise, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new FixtureError('timeout at ' + label)), WAIT_MS);
    })]);
  } finally { clearTimeout(timer); }
}
async function openRuntime(storage, admissionGate) {
  await mkdirSafe(join(storage, 'work'));
  const ctx = new Context();
  const runtime = { ctx, storage, forks: [], handles: [], closed: false, abort: new AbortController() };
  async function mount(plugin, config) {
    const fork = ctx.plugin(plugin, config);
    runtime.forks.push(fork);
    await bounded(fork.await(), 'plugin ready');
  }
  await mount(SessionProjectionRegistry);
  await mount(SessionStore);
  await mount(AgentRegistry);
  await mount(SystemPrompt);
  await mount(LlmRuntime);
  await mount(ToolsService);
  await mount(NativeExecutor);
  await mount(LocalFileSystem, { cwd: join(storage, 'work') });
  await mount(WorkingDirectoryService, { defaultDirectory: join(storage, 'work') });
  await mount(Jsonl, { root: storage, compression: 'none', listConcurrency: 1 });
  await mount(AgentLoop, { agents: [], maxParallelToolCalls: 1 });
  await mount(SubagentRuntime, { maxDepth: 1, maxActiveSubagents: 2 });
  await mount(SessionQueryEngine);
  await mount(Spawn, { providerName: 'spawn' });
  await mount(Fork, { providerName: 'fork' });
  if (admissionGate) {
    // A test adapter at the model peer boundary. LlmRuntime.prepareCall and the
    // AgentLoop admission/Session writer remain actual production methods.
    const info = { provider: 'fixture', id: 'fixture', name: 'Controlled admission peer',
      context: { contextWindow: 8192 }, inputModalities: ['text'], defaultMaxTokens: 64 };
    const adapter = Object.assign(new LlmAdapter(), {
      resolveModel: async () => info,
      prepareCall: async () => ({ model: info, stream: options => (async function* () {
        admissionGate.entered.resolve(options);
        let onAbort;
        try {
          await Promise.race([admissionGate.release.promise, new Promise((_, reject) => {
            onAbort = () => reject(options.signal.reason);
            if (options.signal.aborted) onAbort();
            else options.signal.addEventListener('abort', onAbort, { once: true });
          })]);
          options.signal.throwIfAborted();
          throw new FixtureError('admission peer released without cancellation');
        } finally { if (onAbort) options.signal.removeEventListener('abort', onAbort); }
      })() }),
    });
    ctx.llm.registerAdapter(['fixture'], adapter);
  } else {
    ctx.llm.prepareCall = () => { throw new FixtureError('unexpected model call'); };
  }
  return runtime;
}
async function closeRuntime(runtime) {
  if (runtime.closed) return;
  runtime.closed = true;
  for (const handle of runtime.handles.reverse())
    await bounded(handle.dispose(), 'dispose').catch(() => {});
  for (const fork of runtime.forks.reverse())
    await bounded(fork.dispose(), 'plugin dispose').catch(() => {});
  await bounded(runtime.ctx.fiber.dispose(), 'Context dispose').catch(() => {});
}
async function mkdirSafe(path) {
  const { mkdir } = await import('node:fs/promises');
  await mkdir(path, { recursive: true });
}
async function createLead(runtime) {
  const ctx = runtime.ctx;
  const leadId = randomUUID();
  const handle = await bounded(ctx.agentLoop.createAgent(ctx, {
    sessionId: leadId, agentOptions: { provider: 'fixture', model: 'fixture' },
  }), 'create Lead');
  runtime.handles.push(handle);
  return handle.agent;
}

const recoveryCase = process.env.DSH_RECOVERY_CASE ?? 'all';
assert(['all', 'original', 'admission'].includes(recoveryCase));
function recoveryTest(kind, name, options, body) {
  if (recoveryCase === 'all' || recoveryCase === kind) test(name, options, body);
}

recoveryTest('original', 'claimed task keeps durable identity across two colds', { skip: process.platform === 'win32' ? 'POSIX JSONL writer requires platform native system flock; Windows is syntax-only here' : false }, async t => {
  const root = await mkdtemp(join(tmpdir(), 'dsh-alpha2-cold-e-'));
  let producer, cold1, cold2;
  t.after(async () => {
    for (const rt of [producer, cold1?.cold, cold2?.cold].filter(Boolean).reverse()) await closeRuntime(rt).catch(() => {});
    await rm(root, { recursive: true, force: true }).catch(() => {});
  });
  producer = await openRuntime(join(root, 'producer'));
  const lead = await createLead(producer);
  const childId = randomUUID();
  const claimedReady = deferred();
  producer.ctx.on('agent/inbox/claimed', ({ agent, message: input }) => {
    if (agent.session.id === childId) { claimedReady.resolve(); }
  });
  const activation = await bounded(producer.ctx.subagents.startActivation({
    provider: 'spawn',
    label: 'cold-e child',
    delivery: 'caller',
    signal: producer.abort.signal,
    childId,
    parent: lead,
    prompt: [{ type: 'text', text: 'claimed cold q' }],
  }), 'startActivation');
  const initialId = activation.messageId;
  const child = producer.ctx.agents.get(activation.childId);
  if (child === undefined) throw new FixtureError('child agent missing');
  producer.handles.push({ agent: child, dispose: () => activation.dispose?.() });
  await bounded(claimedReady.promise, 'child claims initial task');
  producer.ctx.subagents.interrupt(child.session.id, lead);
  await bounded(child.whenIdle(), 'child settles after cold interrupt');
  await bounded(producer.ctx.sessions.flush(child.session), 'flush before cold cut');
  producer.abort.abort(new FixtureError('cold cut'));
  await closeRuntime(producer);

  async function coldResume(storage, tag) {
    const cold = await openRuntime(storage);
    const restored = await bounded(cold.ctx.agentLoop.resume(cold.ctx, {
      resumeSessionId: lead.id, agentOptions: { provider: 'fixture', model: 'fixture' },
    }), tag + ' Lead resume');
    cold.handles.push(restored);
    return { cold, restored };
  }

  cold1 = await (async () => {
    const storage = join(root, 'cold1');
    await cp(join(root, 'producer'), storage, { recursive: true, errorOnExist: true, force: false });
    const r = await coldResume(storage, 'cold1');
    const claims = [];
    const anyClaimReady = deferred();
    r.cold.ctx.on('agent/inbox/claimed', ({ agent, message: input }) => {
      if (agent.session.id === childId) {
        if (input?.id === initialId) claims.push(input.id);
        anyClaimReady.resolve(); // the wake message claims on BOTH sides
      }
    });
    const admitted = [];
    const admittedReady = deferred();
    r.cold.ctx.on('agent/pre-step', async ({ agent, messages }, next) => {
      if (agent.session.id === childId) {
        if (messages.some(m => m.id === initialId)) admitted.push(1);
        admittedReady.resolve(); // the wake pre-step happens on BOTH sides
        return { kind: 'reject' };
      }
      return next();
    });
    await bounded(r.cold.ctx.subagents.sendMessage(r.restored.agent, childId, [
      { type: 'text', text: 'wake the child' },
    ], { signal: r.cold.abort.signal }), 'cold1 Lead steers child');
    await bounded(anyClaimReady.promise, 'cold1 child claims the wake (both sides)');
    await bounded(admittedReady.promise, 'cold1 child pre-step (both sides)');
    assert.equal(claims.length, 1,
      'cold1 re-claims the ORIGINAL id exactly once (pristine: 0, patched: 1)');
    await bounded(r.cold.ctx.sessions.flush(r.restored.agent.session), 'cold1 flush');
    return { ...r, claims, admitted };
  })();
  assert.equal(cold1.admitted.length, 1, 'cold1 admits the original id exactly once');

  const child1 = cold1.cold.ctx.agents.get(childId);
  await bounded(child1.whenIdle(), 'cold1 child settles after blocked settlement');
  await bounded(cold1.cold.ctx.sessions.flush(child1.session), 'cold1 child flush');
  const own1 = child1.session.snapshotEvents().slice(child1.session.inheritedEventCount);
  assert.ok(own1.some(e => e.type === 'turn/end' && e.data.reason?.kind === 'blocked'),
    'cold1 recorded the blocked settlement before the cut');
  await closeRuntime(cold1.cold);

  cold2 = await (async () => {
    const storage = join(root, 'cold2');
    await cp(join(root, 'cold1'), storage, { recursive: true, errorOnExist: true, force: false });
    const r = await coldResume(storage, 'cold2');
    const claims = [];
    const anyClaimReady = deferred();
    r.cold.ctx.on('agent/inbox/claimed', ({ agent, message: input }) => {
      if (agent.session.id === childId) {
        if (input?.id === initialId) claims.push(input.id);
        anyClaimReady.resolve();
      }
    });
    const admitted = [];
    const admittedReady = deferred();
    r.cold.ctx.on('agent/pre-step', async ({ agent, messages }, next) => {
      if (agent.session.id === childId) {
        if (messages.some(m => m.id === initialId)) admitted.push(1);
        admittedReady.resolve();
        return { kind: 'reject' };
      }
      return next();
    });
    await bounded(r.cold.ctx.subagents.sendMessage(r.restored.agent, childId, [
      { type: 'text', text: 'wake the child again' },
    ], { signal: r.cold.abort.signal }), 'cold2 Lead steers child');
    await bounded(anyClaimReady.promise, 'cold2 child claims the wake (both sides)');
    await bounded(admittedReady.promise, 'cold2 child pre-step (both sides)');
    const child2 = r.cold.ctx.agents.get(childId);
    await bounded(child2.whenIdle(), 'cold2 child settles');
    await bounded(r.cold.ctx.sessions.flush(child2.session), 'cold2 child flush');
    assert.deepEqual(claims, [], 'cold2 does not re-claim the settled original id');
    assert.equal(admitted.length, 0, 'cold2 does not admit the settled original id');
    const queueCount = child2.inbox.nextTurn.filter(m => m.id === initialId).length +
      child2.inbox.nextStep.filter(m => m.id === initialId).length;
    assert.equal(queueCount, 0, 'cold2 leaves no pending copy of the settled id');
    return { ...r, claims, admitted, queueCount };
  })();
});

// Separate invariant: a durably admitted message must not be reinserted on a
// second cold. The streaming gate is an explicit fake model peer, not a fake
// AgentLoop/projection/recovery algorithm. It cannot finish a turn before cut.
recoveryTest('admission', 'durably admitted original input is not duplicated across the next cold', {
  skip: process.platform === 'win32' ? 'POSIX JSONL writer requires platform native system flock; Windows is syntax-only here' : false,
}, async t => {
  const root = await mkdtemp(join(tmpdir(), 'dsh-alpha2-admitted-cold-'));
  let producer, first, second;
  const gated = { entered: deferred(), release: deferred() };
  t.after(async () => {
    gated.release.resolve();
    for (const runtime of [producer, first?.cold, second?.cold].filter(Boolean).reverse()) {
      await closeRuntime(runtime);
    }
    await rm(root, { recursive: true, force: true });
  });
  producer = await openRuntime(join(root, 'producer-admitted'));
  const lead = await createLead(producer), childId = randomUUID();
  const firstClaim = deferred();
  producer.ctx.on('agent/inbox/claimed', ({ agent }) => {
    if (agent.id === childId) firstClaim.resolve();
  });
  const receipt = await bounded(producer.ctx.subagents.startActivation({
    provider: 'spawn', label: 'durable admission child', delivery: 'caller',
    signal: producer.abort.signal, childId, parent: lead,
    prompt: [{ type: 'text', text: 'ADMISSION_ORIGINAL_ONLY' }],
  }), 'create admission child');
  const originalId = receipt.messageId;
  const sourceChild = producer.ctx.agents.get(childId);
  assert(sourceChild, 'producer child is live');
  producer.handles.push({ agent: sourceChild, dispose: () => receipt.dispose() });
  await bounded(firstClaim.promise, 'producer original claim');
  producer.ctx.subagents.interrupt(childId, lead);
  await bounded(sourceChild.whenIdle(), 'producer interrupted');
  const producerOwn = sourceChild.session.snapshotEvents().slice(sourceChild.session.inheritedEventCount);
  assert.equal(producerOwn.filter(e => e.type === 'user/message' && e.data.id === originalId).length, 0,
    'producer starts with unadmitted claim, not an already-settled task');
  await bounded(producer.ctx.sessions.flush(sourceChild.session), 'producer child flushed');
  await bounded(producer.ctx.sessions.flush(lead.session), 'producer lead flushed');
  await closeRuntime(producer);

  async function resumeRoot(storage, gate) {
    const cold = await openRuntime(storage, gate);
    const handle = await bounded(cold.ctx.agentLoop.resume(cold.ctx, {
      resumeSessionId: lead.id, agentOptions: { provider: 'fixture', model: 'fixture' },
    }), 'resume admission Lead');
    cold.handles.push(handle);
    return { cold, lead: handle.agent };
  }
  const firstStorage = join(root, 'cold-admitted');
  await cp(join(root, 'producer-admitted'), firstStorage, { recursive: true, errorOnExist: true, force: false });
  first = await resumeRoot(firstStorage, gated);
  let reclaimed = 0;
  first.cold.ctx.on('agent/inbox/claimed', ({ agent, message }) => {
    if (agent.id === childId && message.id === originalId) reclaimed++;
  });
  // Use the normal default pre-step decision (enter), not reject/blocked.
  await bounded(first.cold.ctx.subagents.sendMessage(first.lead, childId,
    [{ type: 'text', text: 'WAKE_ADMISSION_ONLY' }], { signal: first.cold.abort.signal }), 'wake first cold');
  const dispatched = await bounded(gated.entered.promise, 'real stream after durable admission');
  const admittedChild = first.cold.ctx.agents.get(childId);
  assert(admittedChild, 'admitted child exists');
  const own = admittedChild.session.snapshotEvents().slice(admittedChild.session.inheritedEventCount);
  const admission = own.filter(e => e.type === 'user/message' && e.data.id === originalId);
  assert.equal(reclaimed, 1, 'first cold recovers exactly one original claim');
  assert.equal(admission.length, 1, 'exactly one durable user/message is the admission oracle');
  assert.equal(dispatched.messages.filter(m => m.id === originalId).length, 1,
    'actual prepared stream sees the same original identity once');
  assert.equal(own.filter(e => e.type === 'agent/inbox/spliced').flatMap(e => e.data.inserted)
    .filter(m => m.id === originalId).length, 2, 'only producer insert plus one recovery insert exist');
  const lastTurn = own.findLast(e => e.type === 'turn/start').data.turn;
  assert.equal(own.some(e => e.type === 'turn/end' && e.data.turn === lastTurn), false,
    'snapshot cut precedes every terminal turn settlement, not just blocked');
  assert.equal(admittedChild.inbox.nextTurn.filter(m => m.id === originalId).length +
    admittedChild.inbox.nextStep.filter(m => m.id === originalId).length, 0);
  await bounded(first.cold.ctx.sessions.flush(admittedChild.session), 'durable admitted child flush');
  await bounded(first.cold.ctx.sessions.flush(first.lead.session), 'first cold Lead flush');
  // The gate holds the actual iterator: no new events can appear while these
  // flushed bytes are copied. Copy before shutdown writes aborted turn closers.
  const crashSnapshot = join(root, 'admitted-crash-snapshot');
  await cp(firstStorage, crashSnapshot, { recursive: true, errorOnExist: true, force: false });
  admittedChild.cancel({ kind: 'user' }, { keepInbox: true });
  gated.release.resolve();
  await bounded(admittedChild.whenIdle(), 'release source child only after cut');
  await closeRuntime(first.cold);

  const secondStorage = join(root, 'cold-after-admission');
  await cp(crashSnapshot, secondStorage, { recursive: true, errorOnExist: true, force: false });
  second = await resumeRoot(secondStorage);
  let originalClaims = 0;
  const wakePreStep = deferred();
  second.cold.ctx.on('agent/inbox/claimed', ({ agent, message }) => {
    if (agent.id === childId && message.id === originalId) originalClaims++;
  });
  second.cold.ctx.on('agent/pre-step', ({ agent }, next) => {
    if (agent.id !== childId) return next();
    wakePreStep.resolve();
    return { kind: 'reject' }; // affects only the new wake after observation.
  });
  await bounded(second.cold.ctx.subagents.sendMessage(second.lead, childId,
    [{ type: 'text', text: 'WAKE_AFTER_DURABLE_ADMISSION' }], { signal: second.cold.abort.signal }), 'wake second cold');
  await bounded(wakePreStep.promise, 'second cold wake reaches real pre-step');
  const recoveredChild = second.cold.ctx.agents.get(childId);
  assert(recoveredChild);
  await bounded(recoveredChild.whenIdle(), 'second cold settled');
  await bounded(second.cold.ctx.sessions.flush(recoveredChild.session), 'second cold child flush');
  const recovered = recoveredChild.session.snapshotEvents().slice(recoveredChild.session.inheritedEventCount);
  assert.equal(originalClaims, 0, 'admitted original is never claimed again');
  assert.equal(recovered.filter(e => e.type === 'user/message' && e.data.id === originalId).length, 1,
    'the durable original admission remains exactly once after the next cold');
  assert.equal(recovered.filter(e => e.type === 'agent/inbox/spliced').flatMap(e => e.data.inserted)
    .filter(m => m.id === originalId).length, 2, 'next cold does not append another recovery insert');
  assert.equal(recoveredChild.inbox.nextTurn.filter(m => m.id === originalId).length +
    recoveredChild.inbox.nextStep.filter(m => m.id === originalId).length, 0, 'no pending original copy');
  t.diagnostic(JSON.stringify({ originalId, producerAdmission: 0, firstColdAdmission: 1,
    nextColdAdmission: 1, nextColdOriginalClaims: originalClaims, cutBeforeTerminal: true }));
});
