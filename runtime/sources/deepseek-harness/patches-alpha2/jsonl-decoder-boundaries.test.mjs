import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { zstdCompressSync } from 'node:zlib';
import { syncBuiltinESMExports } from 'node:module';
import * as zlib from 'node:zlib';
import test from 'node:test';

const base = join(resolve(process.env.DSH_PREFIX), 'node_modules/@deepseek-ai');
const load = name => import(pathToFileURL(join(base, name, 'lib/index.js')));
const [{ Context }, { Session }, { sessionFormatCatalog }, jsonl] = await Promise.all(['cordis','dsh-session','dsh-session-format-catalog','dsh-session-persistence-jsonl'].map(load));
async function fixture(t, suffix, cwd) {
  const root = await fs.mkdtemp(join(tmpdir(), 'decoder-boundary-'));
  const ctx = new Context();
  t.after(async () => { t.mock.restoreAll(); syncBuiltinESMExports(); await ctx.fiber.dispose(); await fs.rm(root,{recursive:true,force:true}); });
  await jsonl.apply(ctx,{root,compression:'zstd'});
  const header = {...Session.create('decoder-' + suffix).header,delegationDepth:0,...cwd === undefined ? {} : {cwd}};
  const frame = zstdCompressSync(JSON.stringify(sessionFormatCatalog.encodeCurrentHeader(header,0))+'\n');
  const path=ctx.sessionPersistence.locate(header).path;
  await fs.mkdir(dirname(path),{recursive:true});
  return {backend:ctx.sessionPersistence,header,frame,path};
}

test('decoder assembles header output larger than 1 MiB without dropping bytes', async t => {
  const f=await fixture(t,'large','/work/'+'abcXYZ'.repeat(220000));
  const header=f.header;
  await fs.writeFile(f.path,zstdCompressSync(JSON.stringify(sessionFormatCatalog.encodeCurrentHeader(header,0))+'\n'));
  const reader=await f.backend.open(f.header.id,'read');
  try { assert.equal(reader.header.cwd,header.cwd); assert.deepEqual((await reader.read()).events,[]); }
  finally { await reader.close(); }
});

test('decoder rejects checksum-corrupt complete frame', async t => {
  const f=await fixture(t,'corrupt');
  const frame=zstdCompressSync(JSON.stringify(sessionFormatCatalog.encodeCurrentHeader(f.header,0))+'\n',{params:{[zlib.constants.ZSTD_c_checksumFlag]:1}});
  frame[frame.length-1]^=0xff;
  await fs.writeFile(f.path,frame);
  await assert.rejects(f.backend.open(f.header.id,'read'),/corrupt|frame.*validation/);
});

test('torn final frame retains complete preceding header', async t => {
  const f=await fixture(t,'torn');
  await fs.writeFile(f.path,Buffer.concat([f.frame,Buffer.from([0x28,0xb5,0x2f])]));
  const reader=await f.backend.open(f.header.id,'read');
  try { assert.equal(reader.header.id,f.header.id); assert.deepEqual((await reader.read()).events,[]); }
  finally { await reader.close(); }
});

test('decode cancellation closes native stream and preserves original abort reason', async t => {
  const f=await fixture(t,'cancel');
  await fs.writeFile(f.path,f.frame);
  const controller=new AbortController(), reason=new Error('decode cancelled');
  const original=zlib.createZstdDecompress;
  // ESM namespace properties are immutable; synchronize a controlled CommonJS boundary.
  const {createRequire}=await import('node:module');
  const builtin=createRequire(import.meta.url)('node:zlib');
  let closed=0;
  t.mock.method(builtin,'createZstdDecompress',(...args)=>{
    const stream=original(...args),close=stream.close.bind(stream);
    stream.close=(...values)=>{closed++;return close(...values);};
    queueMicrotask(()=>controller.abort(reason));
    return stream;
  });
  syncBuiltinESMExports();
  await assert.rejects(f.backend.open(f.header.id,'read',{signal:controller.signal}),error=>error===reason);
  assert(closed>=1,'decoder native stream must close');
});
