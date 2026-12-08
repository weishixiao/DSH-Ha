// Memory-only Plan service acceptance: real PlanModeController, Commands, session and
// projection services in one in-memory Context. No persistence plugin, no flush,
// no resume, no native flock. This suite exercises the wanted/pending boundary
// semantics (pendingIntent restore, boundary plan/mode appends, failed
// command/done preserving wanted) which live in the live session log and the
// projection. It does NOT prove durability or reopen semantics; the original
// disk-backed suites (plan-pending-restore.test.mjs /
// plan-failed-command-pending.test.mjs) cover JSONL close/resume and remain
// required on a POSIX host with the native flock addon.
// Actual services; a failed plan command reaches command/done kind error through
// the session log, the same technique the original suite uses for its
// historical-command case.
import test from 'node:test';
import assert from 'node:assert/strict';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
if (!process.env.DSH_PREFIX) throw Error('Set DSH_PREFIX to an isolated runtime prefix');
const load = name => import(pathToFileURL(join(resolve(process.env.DSH_PREFIX), 'node_modules/@deepseek-ai', name, 'lib/index.js')));
const { Context } = await load('cordis');
let serial = 0;
async function fixture(t) {
  const ctx = new Context();
  const forks = [];
  t.after(async () => {
    for (const fork of forks.reverse()) await fork.dispose();
    await ctx.fiber.dispose();
  });
  for (const name of ['dsh-session-projection', 'dsh-session', 'dsh-agent', 'dsh-llm', 'dsh-tools', 'dsh-system-prompt', 'dsh-commands']) {
    const fork = ctx.plugin((await load(name)).default);
    forks.push(fork); await fork.await();
  }
  const loop = ctx.plugin((await load('dsh-agent-loop')).AgentLoop, { agents: [] });
  forks.push(loop); await loop.await();
  const plan = ctx.plugin((await load('dsh-plan-mode')).PlanModeController, { section: 'Plan fixture guidance.' });
  forks.push(plan); await plan.await();
  const owner = await ctx.agents.create({ sessionId: `plan-mem-${++serial}` });
  const agent = owner.agent;
  return { ctx, agent,
    command: line => ctx.commands.execute(agent, line, [], new AbortController().signal) };
}
function begin(f, active) {
  f.agent.session.append('plan/mode', { active });
  f.agent.session.append('turn/start', { turn: 1 });
}
function end(f) { f.agent.session.append('turn/end', { turn: 1, reason: { kind: 'aborted' } }); }
const modes = f => f.agent.session.snapshotEvents().filter(e => e.type === 'plan/mode');
async function boundary(f, { aborted = false, rejected = false } = {}) {
  const abort = new AbortController();
  if (aborted) abort.abort();
  return f.ctx.waterfall('agent/pre-step', { agent: f.agent, signal: abort.signal, messages: [] },
    async () => rejected ? { kind: 'reject' } : { kind: 'enter', messages: [] });
}

for (const active of [false, true]) test(`queued ${!active} selection shows pending, boundary applies once`, async t => {
  const f = await fixture(t); begin(f, active);
  const command = await f.command(active ? '/plan off' : '/plan');
  assert.equal(command.result.kind, 'success');
  assert.deepEqual(f.ctx.planMode.get(f.agent), { active, pending: !active });
  assert.equal(f.ctx.planMode.selectedActive(f.agent.session), !active);
  const count = modes(f).length;
  await boundary(f, { aborted: true });
  await boundary(f, { rejected: true });
  assert.equal(modes(f).length, count);
  await boundary(f);
  assert.deepEqual(f.ctx.planMode.get(f.agent), { active: !active });
  assert.equal(modes(f).length, count + 1);
  await boundary(f);
  assert.equal(modes(f).length, count + 1);
});

test('failed later command preserves the successful queued selection', async t => {
  const f = await fixture(t); begin(f, false);
  assert.equal((await f.command('/plan')).result.kind, 'success');
  assert.equal(f.ctx.planMode.planState(f.agent.session).wanted, true);
  f.agent.session.append('command/run', { commandId: 'fail-plan', name: 'plan', args: '', source: { kind: 'user' } });
  f.agent.session.append('command/done', { commandId: 'fail-plan', kind: 'error', text: 'Command did not succeed.' });
  assert.deepEqual(f.ctx.planMode.get(f.agent), { active: false, pending: true });
  assert.equal(f.ctx.planMode.planState(f.agent.session).wanted, true, 'failed command keeps wanted');
  assert.equal(f.ctx.planMode.planState(f.agent.session).running, null);
  await boundary(f);
  assert.deepEqual(f.ctx.planMode.get(f.agent), { active: true });
});

test('failure without prior wanted stays empty; successful opposite clears wanted', async t => {
  const f = await fixture(t); begin(f, false);
  f.agent.session.append('command/run', { commandId: 'fail-plan-2', name: 'plan', args: '', source: { kind: 'user' } });
  f.agent.session.append('command/done', { commandId: 'fail-plan-2', kind: 'error', text: 'Command did not succeed.' });
  assert.equal(f.ctx.planMode.planState(f.agent.session).wanted, null);
  assert.deepEqual(f.ctx.planMode.get(f.agent), { active: false });
  await f.command('/plan');
  assert.equal(f.ctx.planMode.planState(f.agent.session).wanted, true);
  assert.equal((await f.command('/plan off')).result.kind, 'success');
  assert.equal(f.ctx.planMode.planState(f.agent.session).wanted, null);
  await boundary(f);
  assert.deepEqual(f.ctx.planMode.get(f.agent), { active: false });
  end(f);
});

test('sequential on/off choices keep same-instance boundary behavior', async t => {
  const f = await fixture(t); begin(f, false);
  assert.deepEqual(f.ctx.planMode.get(f.agent), { active: false });
  await f.command('/plan'); await f.command('/plan off');
  assert.equal(f.ctx.planMode.selectedActive(f.agent.session), false);
  await boundary(f);
  assert.deepEqual(f.ctx.planMode.get(f.agent), { active: false });
  await f.command('/plan'); await boundary(f);
  assert.deepEqual(f.ctx.planMode.get(f.agent), { active: true });
  end(f);
});
