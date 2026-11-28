import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { actionFor, names, resultFor } from './actions.mjs';
import { createPhoneBridge } from '../phone/bridge.mjs';

test('root catalog has only implemented native operations', () => {
  const catalog = JSON.parse(readFileSync(new URL('./catalog.json', import.meta.url)));
  assert.deepEqual(catalog.map(item => item.name).sort(), [...names].sort());
  assert.equal(actionFor('file_read', { path: '/var/jb/etc/example' }).kind, 'root-file_read');
  assert.deepEqual(JSON.parse(actionFor('exec', { executable: '/usr/bin/id', argv: ['-u'], cwd: '/' }).params),
    { executable: '/usr/bin/id', argv: ['-u'], cwd: '/', timeoutMs: 10000 });
});
test('root arguments reject shell-shaped APIs, relative paths and oversized output requests', () => {
  for (const [name, args] of [
    ['exec', { command: 'id', executable: '/usr/bin/id', argv: [], cwd: '/' }],
    ['exec', { executable: 'id', argv: [], cwd: '/' }],
    ['exec', { executable: '/usr/bin/id', argv: ['a\0b'], cwd: '/' }],
    ['exec', { executable: '/usr/bin/id', argv: [], cwd: '/', timeoutMs: 30001 }],
    ['file_read', { path: '/tmp/test', maxBytes: 65537 }],
    ['file_write', { path: '/tmp/test', content: '中'.repeat(22000) }],
    ['probe', { elevated: true }],
  ]) assert.throws(() => actionFor(name, args), { code: 'ERR_IOS_ROOT_INPUT' });
});
test('root results are explicitly untrusted device content', () => {
  assert.deepEqual(resultFor('{"uid":501,"euid":501}'), { data: { uid: 501, euid: 501 }, trust: 'untrusted-device-content' });
  assert.throws(() => resultFor('null'));
});
test('root actions use authenticated local bridge, foreground owner and begin before success', async t => {
  const token = randomBytes(32).toString('hex'), runId = randomUUID();
  const bridge = await createPhoneBridge({ token, runId, rootAction: actionFor, timeoutMs: 2000 });
  t.after(() => bridge.close());
  const execution = { signal: new AbortController().signal, callId: 'root-call', agent: { session: { id: 'root-session' } } };
  const post = async (route, body = {}, auth = token) => {
    const response = await fetch(bridge.endpoint.baseUrl + route, { method: 'POST',
      headers: { authorization: `Bearer ${auth}`, 'content-type': 'application/json' }, body: JSON.stringify({ runId, ...body }) });
    return { status: response.status, body: await response.json() };
  };
  const call = bridge.call('root:probe', {}, execution);
  assert.equal((await post('/claim', {}, 'x'.repeat(64))).status, 403);
  assert.equal((await post('/claim', { background: true })).body.request, null);
  const claimed = (await post('/claim')).body.request;
  assert.deepEqual(claimed.owner, { sessionId: 'root-session', callId: 'root-call' });
  assert.equal(claimed.action.kind, 'root-probe');
  assert.equal((await post('/result', { id: claimed.id, text: '{}', isError: false })).status, 409);
  assert.equal((await post('/begin', { id: claimed.id })).status, 200);
  assert.equal((await post('/result', { id: claimed.id, text: '{}', isError: false })).status, 200);
  assert.equal((await call).isError, false);
});
test('helper source preserves UID checks, paired peer binding, RootHide mapping and bounded drain', () => {
  const source = readFileSync(new URL('../root-helper/main.m', import.meta.url), 'utf8');
  assert.match(source, /getuid\(\) != 0 \|\| geteuid\(\) != 0/);
  assert.match(source, /LOCAL_PEERPID/);
  assert.match(source, /AllowedExecutable isEqualToString/);
  assert.match(source, /CCHmac\(kCCHmacAlgSHA256/);
  assert.match(source, /UsedRequests\[nonce\]/);
  assert.match(source, /substringFromIndex:root\.length/);
  assert.match(source, /pathWithComponents:@\[@"\/", @"var", @"jb"\]/);
  assert.match(source, /while \(drained < MaxBytes &&/);
});
