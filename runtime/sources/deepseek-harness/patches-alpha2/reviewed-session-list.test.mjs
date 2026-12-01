// Real API fixture; synthetic errno injection is limited to explicit test seams.
// All temporary session files live below REVIEWED_SESSION_LIST_WORK.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import { join, dirname, basename } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';
assert(process.env.REVIEWED_SESSION_LIST_WORK, 'private work required');
const load = name => import(pathToFileURL(join(process.env.DSH_PREFIX,'node_modules/@deepseek-ai',name,'lib/index.js')));
const [{Context},{Session},jsonl,errors] = await Promise.all(['cordis','dsh-session','dsh-session-persistence-jsonl','dsh-session-persistence'].map(load));
async function tree(root){
  const out={};
  async function visit(dir){for(const row of await fs.readdir(dir,{withFileTypes:true})){
    const path=join(dir,row.name); if(row.isDirectory()){out[path]='dir';await visit(path);}else out[path]=(await fs.readFile(path)).toString('hex');
  }}
  await visit(root); return out;
}
async function fixture(t, ids=['good','bad']){
 const root=await fs.mkdtemp(join(process.env.REVIEWED_SESSION_LIST_WORK,'isolation-')); const store=join(root,'sessions'); const contexts=[];const paths={};
 t.after(async()=>{for(const ctx of contexts.reverse())await ctx.fiber.dispose();await fs.rm(root,{recursive:true,force:true});});
 const writer=new Context();contexts.push(writer);await jsonl.apply(writer,{root:store,compression:'none',listConcurrency:2});
 for(const id of ids){const cwd=join(root,'workspace');const header=Session.create(id,undefined,{...Session.create(id).header,cwd}).header;
 paths[id]=writer.sessionPersistence.locate(header).path;await fs.mkdir(dirname(paths[id]),{recursive:true});await fs.writeFile(paths[id],await writer.sessionPersistence.encodeMaterialization(header,0,[]));}
 await writer.fiber.dispose();
 async function reader(){const ctx=new Context();contexts.push(ctx);const warnings=[];ctx.logger.exporter({colors:0,export:m=>{if(m.type==='warn')warnings.push(m.args.map(String).join(' '));}});await jsonl.apply(ctx,{root:store,compression:'none',listConcurrency:2});return {ctx,s:ctx.sessionPersistence,warnings};}
 return {root,store,paths,reader};
}
test('public tolerates typed identity mismatch; explicit stat/open stay typed and bytes unchanged',async t=>{
 const f=await fixture(t);const data=JSON.parse((await fs.readFile(f.paths.bad,'utf8')).trim());data.id='wrong';await fs.writeFile(f.paths.bad,JSON.stringify(data)+'\n');
 const before=await tree(f.store);const {s,warnings}=await f.reader();assert.deepEqual((await s.list()).map(x=>x.header.id),['good']);
 assert.ok(warnings.some(w=>w.includes(f.paths.bad)));for(const run of [()=>s.stat('bad'),()=>s.open('bad','read')])await assert.rejects(run,e=>e instanceof errors.SessionPersistenceCorruptionError);
 assert.deepEqual(await tree(f.store),before);
});
test('all duplicate IDs excluded in either order; strict corruption and both physical revisions remain',async t=>{
 const f=await fixture(t), other=await fixture(t,['bad']);const from=dirname(dirname(other.paths.bad));await fs.cp(from,join(f.store,basename(from)),{recursive:true});
 const before=await tree(f.store);const {s}=await f.reader();assert.deepEqual((await s.list()).map(x=>x.header.id),['good'], 'ambiguous IDs must all be excluded');
 const result=await s.listArtifacts(undefined,true);assert.equal(result.revisions.length,3);assert.equal(result.revisions.filter(([p])=>p.includes('bad')).length,2);
 const original=s.listGenerations.bind(s);const digest=await s.historicalCorpusRevision();s.listGenerations=async(...args)=>(await original(...args)).reverse();assert.equal(await s.historicalCorpusRevision(),digest);assert.deepEqual((await s.list()).map(x=>x.header.id),['good']);
 await assert.rejects(s.listArtifacts(),e=>e instanceof errors.SessionPersistenceCorruptionError);await assert.rejects(s.open('bad','read'),e=>e instanceof errors.SessionPersistenceCorruptionError);
 assert.deepEqual(await tree(f.store),before);
});
test('flat layout tolerated by public list without priming strict root encoding',async t=>{
 const f=await fixture(t);const flat=join(dirname(dirname(f.paths.bad)),'legacy.jsonl');await fs.writeFile(flat,'old\n');const before=await tree(f.store);const {s}=await f.reader();
 assert.deepEqual((await s.list()).map(x=>x.header.id).sort(),['bad','good']);assert.equal(s.rootEncodingCheck,undefined);
 await assert.rejects(s.stat('good'),e=>e instanceof errors.SessionFormatUnsupportedError);assert.deepEqual(await tree(f.store),before);
});
test('entry EACCES isolated, unknown/resource errors and abort identity stay fatal',async t=>{
 const f=await fixture(t);const {s,warnings}=await f.reader();const read=s.readGenerationHeader.bind(s);const deny=Object.assign(new Error('synthetic EACCES'),{code:'EACCES'});
 s.readGenerationHeader=async(sel,...args)=>{if(sel.sourcePath===f.paths.bad)throw deny;return read(sel,...args);};
 assert.deepEqual((await s.list()).map(x=>x.header.id),['good']);assert.ok(warnings.some(w=>w.includes(JSON.stringify(f.paths.bad))&&w.includes('EACCES')));
 await assert.rejects(s.stat('bad'),e=>e===deny);
 for(const fault of [new TypeError('bug'),Object.assign(new Error('exhausted'),{code:'EMFILE'})]){s.readGenerationHeader=async()=>{throw fault;};s.listedHeaders.clear();await assert.rejects(s.list(),e=>e===fault);}
 const reason=new Error('cancel identity');const ctrl=new AbortController();s.readGenerationHeader=async()=>{ctrl.abort(reason);throw deny;};s.listedHeaders.clear();await assert.rejects(s.list({signal:ctrl.signal}),e=>e===reason);
});
test('root enumeration EACCES is fatal and valid dot IDs remain visible',async t=>{
 const f=await fixture(t,['good','.ordinary','.retired-valid']);const {s}=await f.reader();assert.deepEqual((await s.list()).map(x=>x.header.id).sort(),['.ordinary','.retired-valid','good']);
 const fault=Object.assign(new Error('root denied'),{code:'EACCES'});s.listProjectDirs=async()=>{throw fault;};await assert.rejects(s.list(),e=>e===fault);
});
test('typed generation and retired-header faults are isolated',async t=>{
 for(const kind of ['retired','version']){const f=await fixture(t);if(kind==='retired'){const data=JSON.parse((await fs.readFile(f.paths.bad,'utf8')).trim());data.sandboxMode='old';await fs.writeFile(f.paths.bad,JSON.stringify(data)+'\n');}else await fs.rename(f.paths.bad,f.paths.bad.replace('session.v4.','session.v3.'));
 const {s}=await f.reader();assert.deepEqual((await s.list()).map(x=>x.header.id),['good']);await assert.rejects(s.stat('bad'),e=>e instanceof errors.SessionPersistenceCorruptionError);}
});
test('real tombstone seam precedes duplicate detection; pending tombstone stays absent',async t=>{
 const f=await fixture(t);const {s}=await f.reader();const marker=id=>join(f.store,'.dsh-go-lifecycle',createHash('sha256').update(id).digest('hex'),'deleted.json');
 const pending=await s.create(Session.create('pending').header); // intentionally unmaterialized; actual tracker supplies the list entry
 for(const id of ['bad','pending']){const path=marker(id);await fs.mkdir(dirname(path),{recursive:true});await fs.writeFile(path,JSON.stringify({version:1,directory:'unused/unused'}));}
 const before=await tree(f.store);assert.equal(s.dshGoDeletion.deleted('bad'),true);assert.deepEqual((await s.list()).map(x=>x.header.id),['good']);assert.equal(await s.stat('bad'),undefined);
 const result=await s.listArtifacts(undefined,true);assert.equal(result.revisions.length,2);assert.deepEqual(await tree(f.store),before);await pending.close();
});
test('stat errno and historical revisions preserve unreadable versus missing states',async t=>{
 const f=await fixture(t);const {s}=await f.reader();const original=s.listGenerations.bind(s);globalThis.__sessionStatFault={path:f.paths.bad,code:'EACCES'};
 try {const unread=await s.listArtifacts(undefined,true);assert.equal(new Map(unread.revisions).get(f.paths.bad),'unreadable:EACCES');await assert.rejects(s.historicalCorpusRevision(),e=>e.code==='EACCES');const digest=await s.historicalCorpusRevision(undefined,true);
 globalThis.__sessionStatFault=undefined;const restored=await s.listArtifacts(undefined,true);assert.notEqual(new Map(restored.revisions).get(f.paths.bad),'unreadable:EACCES');assert.notEqual(await s.historicalCorpusRevision(undefined,true),digest);
 globalThis.__sessionStatFault={path:f.paths.bad,code:'ENOENT'};const missing=await s.listArtifacts(undefined,true);assert.equal(new Map(missing.revisions).get(f.paths.bad),'missing');
 }finally{globalThis.__sessionStatFault=undefined;s.listGenerations=original;}
});

test('individual project and generation-directory errno isolate only the affected item',async t=>{
 const f=await fixture(t),other=await fixture(t,['peer']);const from=dirname(dirname(other.paths.peer));const copied=join(f.store,basename(from));await fs.cp(from,copied,{recursive:true});
 const {s,warnings}=await f.reader();const projects=s.listSessionDirs.bind(s);const denied=Object.assign(new Error('project EPERM'),{code:'EPERM'});
 s.listSessionDirs=async(project,...args)=>{if(project===copied)throw denied;return projects(project,...args);};
 assert.deepEqual((await s.list()).map(x=>x.header.id).sort(),['bad','good']);await assert.rejects(s.historicalCorpusRevision(),e=>e===denied);assert.ok(warnings.some(w=>w.includes(JSON.stringify(copied))));
 s.listSessionDirs=projects;const resolve=s.resolveGenerationInDirectory.bind(s);const fault=Object.assign(new Error('directory EIO'),{code:'EIO'});s.resolveGenerationInDirectory=async(dir,...args)=>{if(dir===dirname(f.paths.bad))throw fault;return resolve(dir,...args);};
 assert.deepEqual((await s.list()).map(x=>x.header.id).sort(),['good','peer']);await assert.rejects(s.stat('bad'),e=>e===fault);
});
test('opposite compression is typed unsupported, isolated, and cannot prime strict cache',async t=>{
 const f=await fixture(t);await fs.writeFile(f.paths.bad+'.zstd','opposite artifact');const before=await tree(f.store);const {s}=await f.reader();
 assert.deepEqual((await s.list()).map(x=>x.header.id),['good']);assert.equal(s.rootEncodingCheck,undefined);await assert.rejects(s.stat('good'),e=>e instanceof errors.SessionFormatUnsupportedError);assert.deepEqual(await tree(f.store),before);
});
test('generation root read failure and strict create retain fatal root semantics',async t=>{
 const f=await fixture(t);const {s}=await f.reader();await fs.rm(f.store,{recursive:true});await fs.writeFile(f.store,'ordinary file');
 await assert.rejects(s.list(),e=>e.code==='ENOTDIR');await assert.rejects(s.create(Session.create('new').header),e=>e.code==='ENOTDIR');
});

test('strict child-catalog scan skips typed bad neighbors but not errno, unknown errors, or abort',async t=>{
 const f=await fixture(t);const {s}=await f.reader();const read=s.readGenerationHeader.bind(s);
 for(const fault of [new errors.SessionPersistenceCorruptionError('typed bad neighbor'),new errors.SessionFormatUnsupportedError('typed unsupported neighbor',{kind:'jsonl',path:f.paths.bad})]){
  s.listedHeaders.clear();s.readGenerationHeader=async(sel,...args)=>{if(sel.sourcePath===f.paths.bad)throw fault;return read(sel,...args);};
  const result=await s.listArtifacts();assert.deepEqual(result.artifacts.map(x=>x.header.id),['good']);assert.equal(result.revisions.length,2);
  await assert.rejects(s.stat('bad'),e=>e===fault);
   // read-open uses the complete-log decoder rather than readGenerationHeader.
   const bytes=await fs.readFile(f.paths.bad);const header=JSON.parse(bytes.toString('utf8').trim());
   header.id='wrong-open-identity';
   try {
    await fs.writeFile(f.paths.bad,JSON.stringify(header)+'\n');s.coldLogMemo.clear();
    await assert.rejects(s.open('bad','read'),e=>e instanceof errors.SessionPersistenceCorruptionError);
   } finally {await fs.writeFile(f.paths.bad,bytes);s.coldLogMemo.clear();}
 }
 for(const fault of [Object.assign(new Error('strict EACCES'),{code:'EACCES'}),new TypeError('strict program error')]){
  s.listedHeaders.clear();s.readGenerationHeader=async(sel,...args)=>{if(sel.sourcePath===f.paths.bad)throw fault;return read(sel,...args);};await assert.rejects(s.listArtifacts(),e=>e===fault);
 }
 s.listedHeaders.clear();const ctrl=new AbortController(),reason=new Error('strict scan cancelled');s.readGenerationHeader=async()=>{ctrl.abort(reason);throw new errors.SessionPersistenceCorruptionError('after cancellation');};await assert.rejects(s.listArtifacts(ctrl.signal),e=>e===reason);
});
