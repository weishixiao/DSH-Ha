// Finite desktop acceptance of the actual staged HMR and Cordis modules.
// Only the timer clock and the clientModules boundary are controlled. No files,
// sockets, manual follower hooks or substitute PluginEvents implementation.
import test from 'node:test';
import assert from 'node:assert/strict';

const moduleUrl = process.env.REVIEWED_OHOS_MODULE;
assert(moduleUrl, 'REVIEWED_OHOS_MODULE is required');
const cordisUrl = new URL('../../cordis/lib/index.js', moduleUrl).href;
const { Context } = await import(cordisUrl);
const { apply } = await import(moduleUrl);

function clock(t) {
  const timers = new Set();
  t.mock.method(globalThis, 'setInterval', (callback, ms) => {
    const timer = { callback, ms, unref() {} };
    timers.add(timer);
    return timer;
  });
  t.mock.method(globalThis, 'clearInterval', timer => { timers.delete(timer); });
  return timers;
}

async function host(t) {
  const ctx = new Context();
  // Empty graph deliberately keeps this check in memory. Bundle-stat/rebuild
  // correctness is outside this fixture's lifecycle-only acceptance scope.
  ctx.provide('clientModules', {
    graph: () => ({ entries: [] }),
    graphFor: () => ({ entries: [] }),
    artifactBaseline: () => undefined,
    rebuilt() {},
    onGraphChanged: () => () => {},
    onRebuilt: () => () => {},
  });
  t.after(async () => { await ctx.fiber.dispose(); });
  const fiber = ctx.plugin(apply, { pollIntervalMs: 1000 });
  await fiber.await();
  const events = ctx.get('pluginEvents');
  assert(events, 'real PluginEvents service registered');
  return { ctx, fiber, events };
}

async function follow(t, h) {
  const controller = new AbortController();
  const stream = h.events.follow(controller.signal);
  // Always abort before returning the generator, including assertion failures.
  t.after(async () => { controller.abort(); await stream.return(); });
  const baseline = await stream.next();
  assert.equal(baseline.done, false);
  assert.equal(baseline.value.type, 'baseline');
  assert.equal(h.events.followers.size > 0, true);
  return { controller, stream };
}

test('real Context mount stays idle without followers', { timeout: 5000 }, async t => {
  const timers = clock(t);
  const h = await host(t);
  assert.equal(timers.size, 0);
  assert.equal(h.events.followers.size, 0);
  await h.fiber.dispose();
  assert.equal(timers.size, 0);
  assert.equal(h.ctx.get('pluginEvents'), undefined);
});

test('real follows share one timer; abort last stops it; reconnect re-arms', { timeout: 5000 }, async t => {
  const timers = clock(t);
  const h = await host(t);
  const first = await follow(t, h);
  const second = await follow(t, h);
  assert.equal(timers.size, 1);
  assert.equal(h.events.followers.size, 2);
  first.controller.abort();
  assert.equal(h.events.followers.size, 1, 'abort removes a paused baseline follower immediately');
  assert.equal(timers.size, 1);
  await first.stream.return();
  second.controller.abort();
  assert.equal(h.events.followers.size, 0);
  assert.equal(timers.size, 0);
  await second.stream.return();
  const again = await follow(t, h);
  assert.equal(timers.size, 1);
  again.controller.abort();
  await again.stream.return();
  assert.equal(timers.size, 0);
});

test('two real Hosts keep followers and polling independent across abort/dispose', { timeout: 5000 }, async t => {
  const timers = clock(t);
  const a = await host(t);
  const b = await host(t);
  const af = await follow(t, a);
  const bf = await follow(t, b);
  assert.equal(timers.size, 2);
  af.controller.abort();
  await af.stream.return();
  assert.equal(timers.size, 1);
  assert.equal(b.events.followers.size, 1);
  const bTimer = [...timers][0];
  await a.fiber.dispose();
  assert.equal(timers.size, 1);
  assert(timers.has(bTimer), 'disposing A preserves the same B timer');
  bf.controller.abort();
  await bf.stream.return();
  assert.equal(timers.size, 0);
});

test('plugin disposal closes a waiting real stream and retires its timer', { timeout: 5000 }, async t => {
  const timers = clock(t);
  const h = await host(t);
  const live = await follow(t, h);
  assert.equal(timers.size, 1);
  const pending = live.stream.next();
  await h.fiber.dispose();
  assert.equal((await pending).done, true, 'service disposal wakes and closes the pending stream');
  assert.equal(h.events.followers.size, 0);
  assert.equal(h.ctx.get('pluginEvents'), undefined);
  assert.equal(timers.size, 0);
  live.controller.abort();
  await live.stream.return();
  assert.equal(timers.size, 0, 'late abort/finally never re-arms a retired poller');
});
