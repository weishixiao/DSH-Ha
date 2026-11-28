import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {syncBuiltinESMExports} from 'node:module';
import {createHash} from 'node:crypto';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import {pathToFileURL} from 'node:url';
import test from 'node:test';
const {withFileLock}=await import(pathToFileURL(join(resolve(process.env.DSH_PREFIX),'node_modules/@deepseek-ai/dsh-atomic-write/lib/index.js')));
async function fixture(t){
 const dir=await fs.mkdtemp(join(tmpdir(),'claim-boundary-'));const filename=join(dir,'data'),record='2147483647\n';
 t.after(async()=>{t.mock.restoreAll();syncBuiltinESMExports();await fs.rm(dir,{recursive:true,force:true});});
 const kill=process.kill.bind(process);t.mock.method(process,'kill',(pid,...args)=>{if(pid===2147483647)throw Object.assign(new Error('dead fixture'),{code:'ESRCH'});return kill(pid,...args);});
 await fs.writeFile(filename+'.lock',record);
 const claim=filename+'.lock.takeover-'+createHash('sha256').update(record).digest('hex').slice(0,16);
 return{filename,record,claim};
}
for(const mode of ['write','close'])test(`${mode} failure removes acquired claim, closes descriptor and retains original error`,async t=>{
 const f=await fixture(t),failure=Object.assign(new Error('fixture '+mode),{code:'EIO'}),open=fs.open;
 let closes=0,operations=0,descriptor;
 t.mock.method(fs,'open',async(...args)=>{const h=await open(...args);if(String(args[0])===f.claim){descriptor=h;const close=h.close.bind(h);h.writeFile=async()=>{if(mode==='write')throw failure;};h.close=async()=>{closes++;await close();if(mode==='close')throw failure;};}return h;});
 // Baseline uses writeFile; make its failure occur after the same exclusive acquisition.
 const write=fs.writeFile;t.mock.method(fs,'writeFile',async(path,...args)=>{if(String(path)===f.claim){await write(path,'',{flag:'wx'});throw failure;}return write(path,...args);});
 syncBuiltinESMExports();
 await assert.rejects(withFileLock(f.filename,()=>{operations++;},{waitMs:0}),error=>error===failure);
 assert.equal(operations,0);assert.equal(closes,1);assert.equal(descriptor.fd,-1);
 await assert.rejects(fs.stat(f.claim),{code:'ENOENT'});assert.equal(await fs.readFile(f.filename+'.lock','utf8'),f.record);
});
test('write error identity survives simultaneous close and rm failures with explicit diagnostics',async t=>{
 const f=await fixture(t),primary=new Error('primary write'),closeError=new Error('close failure'),removeError=new Error('remove failure'),open=fs.open,rm=fs.rm,warnings=[];
 t.mock.method(process,'emitWarning',(error,options)=>{warnings.push({error,options});});
 t.mock.method(fs,'open',async(...args)=>{const h=await open(...args);if(String(args[0])===f.claim){const close=h.close.bind(h);h.writeFile=async()=>{throw primary;};h.close=async()=>{await close();throw closeError;};}return h;});
 t.mock.method(fs,'rm',async(path,...args)=>{if(String(path)===f.claim)throw removeError;return rm(path,...args);});syncBuiltinESMExports();
 await assert.rejects(withFileLock(f.filename,()=>assert.fail('must not run'),{waitMs:0}),error=>error===primary);
 assert.deepEqual(warnings.map(x=>x.error),[closeError,removeError]);assert(warnings.every(x=>x.options.code==='DSH_CLAIM_CLEANUP_FAILED'));
 assert.equal((await fs.stat(f.claim)).size,0);assert.equal(await fs.readFile(f.filename+'.lock','utf8'),f.record);
});
for(const code of ['EEXIST','EPERM'])test(`${code} before claim acquisition never removes another claimant`,async t=>{
 const f=await fixture(t),contents='another claimant\n';await fs.writeFile(f.claim,contents);
 const open=fs.open;t.mock.method(fs,'open',async(path,...args)=>{if(String(path)===f.claim)throw Object.assign(new Error(code),{code});return open(path,...args);});syncBuiltinESMExports();
 await assert.rejects(withFileLock(f.filename,()=>assert.fail('operation must not run'),{waitMs:0}),/timed out waiting/);
 assert.equal(await fs.readFile(f.claim,'utf8'),contents);assert.equal(await fs.readFile(f.filename+'.lock','utf8'),f.record);
});
test('ordinary takeover closes its claim descriptor and later writer recovers after a write failure',async t=>{
 const f=await fixture(t),open=fs.open;let closes=0,first=true;
 t.mock.method(fs,'open',async(...args)=>{const h=await open(...args);if(String(args[0])===f.claim){const close=h.close.bind(h),write=h.writeFile.bind(h);h.close=async()=>{closes++;await close();};h.writeFile=async(...values)=>{if(first){first=false;throw new Error('first claim failed');}return write(...values);};}return h;});syncBuiltinESMExports();
 await assert.rejects(withFileLock(f.filename,()=>assert.fail('first must not run'),{waitMs:0}),/first claim failed/);
 assert.equal(await withFileLock(f.filename,()=>42,{waitMs:0}),42);assert.equal(closes,2);
 await assert.rejects(fs.stat(f.claim),{code:'ENOENT'});await assert.rejects(fs.stat(f.filename+'.lock'),{code:'ENOENT'});
});
