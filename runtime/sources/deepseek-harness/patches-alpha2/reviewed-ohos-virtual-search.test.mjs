// Actual tool/ripgrep modules. Only subprocess execution is a recording boundary.
import test from 'node:test';
import assert from 'node:assert/strict';
import { join } from 'node:path';
const rg=await import(process.env.REVIEWED_RG_URL);
const stage=process.env.REVIEWED_VIRTUAL_STAGE;
const key=Symbol.for('dsh.go.ohos.sim');
function simulate(t,on){const prior=Object.getOwnPropertyDescriptor(globalThis,key);if(on)globalThis[key]=true;else delete globalThis[key];t.after(()=>{if(prior)Object.defineProperty(globalThis,key,prior);else delete globalThis[key];});}
if(stage==='virtual'){
 const bash=await import(process.env.REVIEWED_BASH_URL);
 test('actual new ripgrep resolver returns the virtual executable before native lookup',async t=>{
  simulate(t,true);assert.equal(await rg.resolveRgPath(),'/dsh-go/ohos/bin/rg');
 });
 test('actual bash description exposes virtual commands and original instructions',t=>{
  simulate(t,true);const text=bash.bashDescription({get:()=>({capabilities:{kind:'virtual',commands:['echo','rg']}})});
  assert.match(text,/echo, rg/);assert.match(text,/鸿蒙本机使用虚拟 shell/);assert.match(text,/Provide `description` before `command`/);
 });
 test('non-OH actual bash description retains original text and omits virtual capabilities',t=>{
  simulate(t,false);const text=bash.bashDescription({get(){throw Error('non-OH never queries virtual service');}});
  assert.match(text,/Execute a bash command/);assert.doesNotMatch(text,/鸿蒙本机使用虚拟 shell/);
 });
}else{
 const search=await import(process.env.REVIEWED_SEARCH_URL);
 const signal=()=>new AbortController().signal;
 const handle=()=>({done:Promise.resolve({exitCode:0,signal:null}),collected:{stdout:{readFrom:()=>({text:'result\n',lossy:false})},stderr:{readFrom:()=>({text:'',lossy:false})}}});
 test('actual search prepares the complete argv and spawns the unchanged ticket exactly once',async t=>{
  simulate(t,true);let prepared,spawned,spawns=0;const root=join(process.cwd(),'workspace'),cwd=join(root,'nested'),ticket=['/virtual/ticket','one'],s=signal();
  const ctx={workingDirectory:{ensure:async()=>cwd},subprocess:{prepare:async(argv,policy,abort)=>{prepared={argv,policy,abort};return ticket;},spawn:spec=>{spawns++;spawned=spec;return handle();}}};
  const result=await search.runRipgrep(ctx,{signal:s,agent:{session:{header:{cwd:root}}}},'grep',['--files','--hidden'],1000,50,500);
  assert(prepared,'actual prepare boundary was reached');assert.deepEqual(prepared.argv,['/dsh-go/ohos/bin/rg','--no-config','--files','--hidden']);
  assert.deepEqual(prepared.policy,{mode:'read-only',workspaceRoot:root});assert.equal(prepared.abort,s);
  assert.equal(spawned.argv,ticket);assert.equal(spawned.cwd,cwd);assert.equal(spawned.signal,s);assert.equal(spawns,1);assert.equal(result.stdout,'result\n');
 });
 test('actual search rejects absent confinement or session root before any spawn',async t=>{
  simulate(t,true);let spawns=0;const root=join(process.cwd(),'workspace'),s=signal();
  const ctx={workingDirectory:{ensure:async()=>join(root,'nested')},subprocess:{spawn(){spawns++;return handle();}}};
  await assert.rejects(search.runRipgrep(ctx,{signal:s,agent:{session:{header:{cwd:root}}}},'grep',[],1000,50,500),e=>e.code==='SEARCH_FAILED'&&e.cause?.code==='ERR_OHOS_CONFINEMENT_UNAVAILABLE');
  assert.equal(spawns,0);
  await assert.rejects(search.runRipgrep(ctx,{signal:s,agent:{session:{header:{}}}},'grep',[],1000,50,500),e=>e.code==='SEARCH_FAILED'&&e.cause?.code==='EACCES');
  assert.equal(spawns,0);
 });
 test('non-OH actual spawnRipgrep prepends executable and no-config once without prepare',async t=>{
  simulate(t,false);let spawned,spawns=0;const cwd=join(process.cwd(),'workspace'),s=signal();
  const executable=await rg.resolveRgPath();assert.notEqual(executable,'/dsh-go/ohos/bin/rg');
  const ctx={workingDirectory:{ensure:async()=>cwd},subprocess:{prepare(){assert.fail('non-OH must not prepare OH ticket');},spawn:spec=>{spawns++;spawned=spec;return handle();}}};
  const result=await search.runRipgrep(ctx,{signal:s,agent:{session:{header:{cwd}}}},'grep',['--files'],1000,50,500);
  assert.deepEqual(spawned.argv,[executable,'--no-config','--files']);assert.equal(spawns,1);assert.equal(spawned.signal,s);assert.equal(result.stdout,'result\n');
 });
}
