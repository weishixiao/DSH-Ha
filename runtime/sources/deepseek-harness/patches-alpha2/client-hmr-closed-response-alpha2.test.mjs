// Read-only cancellation evidence for alpha.2's replacement HMR async stream.
// This tests exact source methods, not an HTTP Host or a retirement decision.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import vm from 'node:vm';

assert(process.env.DSH_PREFIX, 'Set DSH_PREFIX to the pristine alpha.2 lock tree');
const require = createRequire(join(process.env.DSH_PREFIX, 'package.json'));
const {Deque} = require('@deepseek-ai/dsh-deque');
const source = readFileSync(process.env.HMR_MODULE
  ?? join(process.env.DSH_PREFIX, 'node_modules/@deepseek-ai/dsh-client-hmr/lib/index.js'), 'utf8');
const followerStart = source.indexOf('var Follower = class {');
const followerEnd = source.indexOf('\n};', followerStart) + '\n};'.length;
const methodStart = source.indexOf('\t\tasync *follow(signal) {');
const methodEnd = source.indexOf('\n\t\tpublish(frame) {', methodStart);
assert(followerStart >= 0 && followerEnd > followerStart && methodStart >= 0 && methodEnd > methodStart);

function fixture(graphFor = () => ({version: 1})) {
  return vm.runInNewContext(`${source.slice(followerStart, followerEnd)}\n({
    followers: new Set(), ctx: {invocation: {}, clientModules: {graphFor}},
    ${source.slice(methodStart, methodEnd)}
  })`, {Deque, graphFor, principalOf: () => undefined});
}

test('already-aborted stream never installs a follower or reads its graph', async () => {
  let reads = 0;
  const service = fixture(() => {reads++; return {};});
  const abort = new AbortController(); const reason = new Error('generation already closed'); abort.abort(reason);
  await assert.rejects(service.follow(abort.signal).next(), error => error === reason);
  assert.equal(service.followers.size, 0); assert.equal(reads, 0);
});

test('abort after baseline releases follower at the next generator step', async () => {
  const service = fixture(); const abort = new AbortController(); const stream = service.follow(abort.signal);
  assert.equal((await stream.next()).value.type, 'baseline'); assert.equal(service.followers.size, 1);
  abort.abort(); assert.equal((await stream.next()).done, true); assert.equal(service.followers.size, 0);
});

test('abort releases a paused follower even when the consumer never requests another frame', async () => {
  const service = fixture(); const abort = new AbortController(); const stream = service.follow(abort.signal);
  await stream.next(); const [follower] = service.followers;
  abort.abort();
  try {
    assert.equal(follower.closed, true);
    assert.equal(service.followers.size, 0);
    for (const current of service.followers) current.push({type: 'late-change'});
    assert.equal(follower.take(), undefined);
  } finally {await stream.return();}
});

test('abort wakes a stream blocked waiting for graph changes', async () => {
  const service = fixture(); const abort = new AbortController(); const stream = service.follow(abort.signal);
  await stream.next(); const waiting = stream.next(); abort.abort();
  assert.equal((await waiting).done, true); assert.equal(service.followers.size, 0);
});

test('consumer return disposes the registered follower', async () => {
  const service = fixture(); const stream = service.follow(new AbortController().signal);
  await stream.next(); assert.equal(service.followers.size, 1);
  assert.equal((await stream.return()).done, true); assert.equal(service.followers.size, 0);
});

test('baseline failure also executes follower cleanup', async () => {
  const error = new Error('graph failed'); const service = fixture(() => {throw error;});
  await assert.rejects(service.follow(new AbortController().signal).next(), actual => actual === error);
  assert.equal(service.followers.size, 0);
});

test('service closing followers wakes pending readers and releases subscriptions', async () => {
  const service = fixture(); const stream = service.follow(new AbortController().signal);
  await stream.next(); const waiting = stream.next();
  for (const follower of service.followers) follower.close();
  assert.equal((await waiting).done, true); assert.equal(service.followers.size, 0);
});
