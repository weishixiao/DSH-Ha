// Finite actual helper/inode-lock tests. No native binding is substituted.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,writeFile,readFile,rm,open} from 'node:fs/promises';
import {join} from 'node:path';
const session=await import(process.env.REVIEWED_SESSION_URL);
const atomic=process.env.REVIEWED_PUBLICATION_STAGE==='atomic';
const attachment=atomic?await import(process.env.REVIEWED_ATTACHMENT_URL):null;
const work=process.env.REVIEWED_PUBLICATION_WORK;
assert(work);
const errno=code=>Object.assign(Error(code),{code});
if(!atomic){
 test('actual exclusive fallback retains complete source and preserves existing target',async()=>{
  const root=await mkdtemp(join(work,'session-pub-'));
  try{const src=join(root,'src'),dst=join(root,'dst');await writeFile(src,'complete');
   const fs={link:async()=>{throw errno('EPERM');},open};
   await session.publishOhosExclusive(src,dst,fs);
   assert.equal(await readFile(src,'utf8'),'complete');assert.equal(await readFile(dst,'utf8'),'complete');
   await assert.rejects(session.publishOhosExclusive(src,dst,fs),{code:'EEXIST'});
   assert.equal(await readFile(dst,'utf8'),'complete');
  }finally{await rm(root,{recursive:true,force:true});}
 });
 test('actual main-thread inode lock rejects second owner and releases on close',async()=>{
  const root=await mkdtemp(join(work,'session-lock-'));let a,b;
  try{const path=join(root,'lock');a=await open(path,'w');b=await open(path,'r+');
   await session.tryLockOhos(a);await session.tryLockOhos(a);
   await assert.rejects(session.tryLockOhos(b),{code:'EAGAIN'});
   await a.close();await session.tryLockOhos(b);await b.close();
  }finally{await a?.close();await b?.close();await rm(root,{recursive:true,force:true});}
 });
}else{
 for(const [name,mod]of[['session',session],['attachment',attachment]]){
  test(name+' actual publication boundary requires a valid preload',async()=>{
   const key=Symbol.for('dsh.go.ohos.publication');const prior=Object.getOwnPropertyDescriptor(globalThis,key);
   try{for(const value of [undefined,{protocolVersion:2,publish(){}},{protocolVersion:1}]){
    if(value===undefined)delete globalThis[key];else globalThis[key]=value;
    await assert.rejects(mod.publishOhosExclusive('source','target'),{code:'ERR_OHOS_PUBLICATION_PRELOAD_MISSING'});
   }}finally{if(prior)Object.defineProperty(globalThis,key,prior);else delete globalThis[key];}
  });
  test(name+' actual boundary delegates unchanged source target fs and result',async()=>{
   const key=Symbol.for('dsh.go.ohos.publication');const prior=Object.getOwnPropertyDescriptor(globalThis,key);
   const fs={link(){},open(){}};let seen;const result={published:true};
   globalThis[key]={protocolVersion:1,publish(...args){seen=args;return result;}};
   try{assert.equal(await mod.publishOhosExclusive('source','target',fs),result);assert.deepEqual(seen,['source','target',{fs}]);}
   finally{if(prior)Object.defineProperty(globalThis,key,prior);else delete globalThis[key];}
  });
 }
}
