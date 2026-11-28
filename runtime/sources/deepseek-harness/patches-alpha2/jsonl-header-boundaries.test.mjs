import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { randomBytes } from 'node:crypto';
import { syncBuiltinESMExports } from 'node:module';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { zstdCompressSync } from 'node:zlib';
import test from 'node:test';
const load = name => import(pathToFileURL(join(resolve(process.env.DSH_PREFIX), 'node_modules/@deepseek-ai', name, 'lib/index.js')));
const [{ Context }, { Session }, { sessionFormatCatalog }, jsonl] = await Promise.all(['cordis', 'dsh-session', 'dsh-session-format-catalog', 'dsh-session-persistence-jsonl'].map(load));

async function fixture(t, suffix) {
  const root = await fs.mkdtemp(join(tmpdir(), 'header-boundary-'));
  const ctx = new Context();
  t.after(async () => { t.mock.restoreAll(); syncBuiltinESMExports(); await ctx.fiber.dispose(); await fs.rm(root, {recursive:true, force:true}); });
  await jsonl.apply(ctx, { root, compression: 'zstd' });
  const header = {...Session.create('large-' + suffix).header, cwd: '/work/' + randomBytes(24000).toString('hex'), delegationDepth: 0};
  const frame = zstdCompressSync(JSON.stringify(sessionFormatCatalog.encodeCurrentHeader(header, 0)) + '\n');
  assert(frame.length > 8192, 'fixture must need multiple physical reads');
  const path = ctx.sessionPersistence.locate(header).path;
  await fs.mkdir(dirname(path), { recursive:true });
  await fs.writeFile(path, frame);
  return { backend: ctx.sessionPersistence, header, frame, path };
}

test('multi-chunk header survives reused read buffer and ignores corrupt event tail', async t => {
  const f = await fixture(t, 'valid');
  await fs.appendFile(f.path, Buffer.from('invalid event frame'));
  const listed = await f.backend.list();
  assert.deepEqual(listed.map(x => x.header.id), [f.header.id]);
  assert.equal(listed[0].header.cwd, f.header.cwd);
  await assert.rejects(f.backend.open(f.header.id, 'read'), /corrupt|frame/);
});

test('cancellation after second physical header read propagates original reason and closes handle', async t => {
  const f = await fixture(t, 'cancel');
  const controller = new AbortController();
  const reason = new Error('fixture header cancelled');
  const open = fs.open;
  let reads = 0, closed = 0;
  t.mock.method(fs, 'open', async (...args) => {
    const handle = await open(...args);
    if (String(args[0]) === f.path) {
      const read = handle.read.bind(handle), close = handle.close.bind(handle);
      handle.read = async (...values) => { const result = await read(...values); if (++reads === 2) controller.abort(reason); return result; };
      handle.close = async () => { closed++; return close(); };
    }
    return handle;
  });
  syncBuiltinESMExports();
  await assert.rejects(f.backend.list({signal:controller.signal}), error => error === reason);
  assert.equal(reads, 2);
  assert.equal(closed, 1);
});

test('truncated multi-chunk header is omitted from discovery and targeted open rejects', async t => {
  const f = await fixture(t, 'truncated');
  await fs.writeFile(f.path, f.frame.subarray(0, f.frame.length - 3));
  assert.deepEqual(await f.backend.list(), []);
  await assert.rejects(f.backend.open(f.header.id, 'read'), /corrupt|header|frame/);
});
