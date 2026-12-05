// Six real-filesystem helper contracts. Publication is exclusive, not atomic:
// partial targets may remain visible after failure. No provider-adjacent writes.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { setImmediate as settle } from 'node:timers/promises';

// The validator prepends the actual module hook and binds these two exports.
const { publishOhosExclusive, ohosPublications } = globalThis.__reviewedAttachment;
const base = resolve(process.env.REVIEWED_ATTACHMENT_WORK);
const denied = async () => { throw errno('EACCES'); };
const errno = code => Object.assign(new Error(code), { code });
const deferred = () => Promise.withResolvers();
async function fixture(t) {
  const root = await fs.mkdtemp(join(base, 'case-'));
  const source = join(root, 'source'), target = join(root, 'target');
  const bytes = Buffer.alloc(200000, 0xc3);
  await fs.writeFile(source, bytes);
  t.after(async () => { await fs.rm(root, { recursive: true, force: true }); });
  return { root, source, target, bytes };
}
async function barrier(promise) {
  let timer;
  try { return await Promise.race([promise, new Promise((_, reject) => {
    timer = setTimeout(() => reject(Error('barrier timeout')), 3000);
  })]); } finally { clearTimeout(timer); }
}

// Each test is bounded; gates are released even when a preceding assertion fails.
test('multi-chunk fallback preserves source and exposes partial bytes until completion', { timeout: 6000 }, async t => {
  const f = await fixture(t), entered = deferred(), release = deferred();
  let writes = 0;
  const handles = [];
  const publication = publishOhosExclusive(f.source, f.target, { link: denied,
    async open(path, ...args) {
      const handle = await fs.open(path, ...args); handles.push(handle);
      if (args[0] === 'wx') {
        const write = handle.writeFile.bind(handle);
        handle.writeFile = async bytes => { await write(bytes); if (++writes === 1) {
          entered.resolve(); await release.promise;
        } };
      }
      return handle;
    } });
  const outcome = publication.then(() => ({ ok: true }), error => ({ error }));
  try {
    await barrier(entered.promise);
    const partial = await fs.readFile(f.target);
    assert.equal(partial.length, 65536, 'target is visibly partial before completion');
    assert.deepEqual(partial, f.bytes.subarray(0, 65536));
  } finally { release.resolve(); }
  const result = await outcome;
  assert.equal(result.error, undefined);
  assert.ok(writes > 1);
  assert.deepEqual(await fs.readFile(f.target), f.bytes);
  assert.deepEqual(await fs.readFile(f.source), f.bytes);
  assert.ok(handles.every(h => h.fd === -1));
  if (process.platform !== 'win32') assert.equal((await fs.stat(f.target)).mode & 0o777, 0o600);
});

test('EEXIST and unrelated EIO propagate without copy or clobber', { timeout: 6000 }, async t => {
  const f = await fixture(t);
  await fs.writeFile(f.target, 'competitor');
  for (const code of ['EEXIST', 'EIO']) {
    const error = errno(code);
    await assert.rejects(publishOhosExclusive(f.source, f.target, {
      link: async () => { throw error; }, open: async () => assert.fail('no copy for ' + code),
    }), actual => actual === error);
    assert.equal(await fs.readFile(f.target, 'utf8'), 'competitor');
  }
});

test('exclusive fallback never follows a competing target symlink', { timeout: 6000 }, async t => {
  const f = await fixture(t), precious = join(f.root, 'precious');
  await fs.writeFile(precious, 'keep');
  // Host symlink support is required; no skip is accepted as successful proof.
  await fs.symlink(precious, f.target, 'file');
  await assert.rejects(publishOhosExclusive(f.source, f.target, { link: denied, open: fs.open }), { code: 'EEXIST' });
  assert.equal(await fs.readFile(precious, 'utf8'), 'keep');
  assert.equal((await fs.lstat(f.target)).isSymbolicLink(), true);
  assert.deepEqual(await fs.readFile(f.source), f.bytes);
});

test('partial failure retains bytes closes handles and releases the publication queue', { timeout: 6000 }, async t => {
  const f = await fixture(t), handles = [];
  await assert.rejects(publishOhosExclusive(f.source, f.target, { link: denied,
    async open(path, ...args) {
      const handle = await fs.open(path, ...args); handles.push(handle);
      if (args[0] === 'wx') handle.writeFile = async () => {
        await handle.write('partial'); throw errno('ENOSPC');
      };
      return handle;
    } }), { code: 'ENOSPC' });
  assert.ok(handles.every(h => h.fd === -1));
  assert.equal(await fs.readFile(f.target, 'utf8'), 'partial');
  assert.deepEqual(await fs.readFile(f.source), f.bytes);
  assert.equal(ohosPublications.size, 0, 'failed publisher releases queue');
  await assert.rejects(barrier(publishOhosExclusive(f.source, f.target, { link: denied, open: fs.open })), { code: 'EEXIST' });
});

test('second publisher waits at a real write barrier before entering link or open', { timeout: 6000 }, async t => {
  const f = await fixture(t), entered = deferred(), release = deferred();
  let secondLinks = 0, secondOpens = 0;
  const first = publishOhosExclusive(f.source, f.target, { link: denied,
    async open(path, ...args) {
      const handle = await fs.open(path, ...args);
      if (args[0] === 'wx') {
        const write = handle.writeFile.bind(handle);
        let held = false;
        handle.writeFile = async bytes => { await write(bytes); if (!held) {
          held = true; entered.resolve(); await release.promise;
        } };
      }
      return handle;
    } });
  const firstOutcome = first.then(() => ({}), error => ({ error }));
  let secondOutcome, observedFailure;
  try {
    await barrier(entered.promise);
    secondOutcome = publishOhosExclusive(f.source, f.target, {
      async link() { secondLinks++; throw errno('EACCES'); },
      async open(...args) { secondOpens++; return fs.open(...args); },
    }).then(() => ({}), error => ({ error }));
    await settle();
    assert.equal(secondLinks, 0, 'second publisher must wait before link');
    assert.equal(secondOpens, 0, 'second publisher must wait before open');
  } catch (error) { observedFailure = error; }
  finally { release.resolve(); }
  const firstResult = await firstOutcome;
  const second = secondOutcome ? await barrier(secondOutcome) : undefined;
  if (observedFailure) throw observedFailure;
  assert.equal(firstResult.error, undefined);
  assert.equal(second.error?.code, 'EEXIST');
  assert.equal(secondLinks, 1);
  assert.deepEqual(await fs.readFile(f.target), f.bytes);
  assert.equal(ohosPublications.size, 0);
});

test('failed old descriptor cannot unlink a real replacement pathname', { timeout: 6000 }, async t => {
  const f = await fixture(t), moved = join(f.root, 'old-inode'), handles = [];
  await assert.rejects(publishOhosExclusive(f.source, f.target, { link: denied,
    async open(path, ...args) {
      const handle = await fs.open(path, ...args); handles.push(handle);
      if (args[0] === 'wx') handle.writeFile = async () => {
        await handle.write('old partial');
        await fs.rename(f.target, moved);
        await fs.writeFile(f.target, 'replacement', { flag: 'wx' });
        throw errno('ENOSPC');
      };
      return handle;
    } }), { code: 'ENOSPC' });
  assert.equal(await fs.stat(f.target).then(() => true, () => false), true, 'replacement pathname survives failed publisher');
  assert.equal(await fs.readFile(f.target, 'utf8'), 'replacement');
  assert.equal(await fs.readFile(moved, 'utf8'), 'old partial');
  assert.deepEqual(await fs.readFile(f.source), f.bytes);
  assert.ok(handles.every(h => h.fd === -1));
  assert.equal(ohosPublications.size, 0);
});
