// Exact alpha.2 deletion integration methods; synthetic services, no disk/fsync substitution.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import vm from 'node:vm';
assert(process.env.DSH_PREFIX && process.env.DELETION_MODULES);
const require=createRequire(join(process.env.DSH_PREFIX,'package.json'));
const {parse}=require('acorn');const {simple}=require('acorn-walk');
function method(packageName,className,name){
 const source=readFileSync(join(process.env.DELETION_MODULES,packageName+'.mjs'),'utf8');let found;
 simple(parse(source,{ecmaVersion:'latest',sourceType:'module'}),{VariableDeclarator(node){
  if(node.id.name===className&&node.init?.type==='ClassExpression')found=node.init.body.body.find(m=>m.key?.name===name);
 }});assert(found,`${className}.${name}`);return source.slice(found.start,found.end);
}
function createFixture({seed,failAppend=false,denyAt=0}={}){
 const state={admissions:0,parents:0,append:0,flush:0,close:0,registered:0};
 const handle={append:async events=>{state.append++;assert.equal(events,seed);if(failAppend)throw new Error('seed append failed');},
  flush:async()=>{state.flush++;},close:async()=>{state.close++;}};
 const code=method('dsh-session-persistence-jsonl','JsonlSessionPersistence','create');
 const service=vm.runInNewContext('({'+code+'})',{
  materializeCreateHeader: h=>({...h}),toHeaderLine:()=>{},SessionLogOffset:x=>x,
  JsonlSessionHandle:class{constructor(){return handle;}},SessionAlreadyExistsError:class extends Error{},
 });
 Object.assign(service,{dshGoDeletion:{assertAdmit(){if(++state.admissions===denyAt)throw new Error('deleted');},assertParent(){state.parents++;}},
  ensureRootEncoding:async()=>{},findLog:async()=>undefined,
  tracker:{hasPending:()=>false,registerCreated(){state.registered++;},adopt:value=>value}});
 return {state,service,handle,options:seed===undefined?{}:{parentSource:{events:seed}}};
}
test('seeded creation retains alpha.2 append and both admission checks',async()=>{
 const f=createFixture({seed:[{seq:1}]});assert.equal(await f.service.create({id:'child'},f.options),f.handle);
 assert.equal(f.state.admissions,2);assert.equal(f.state.parents,2);assert.equal(f.state.append,1);assert.equal(f.state.registered,1);
});
test('empty seed flushes while unseeded creation stays lazy',async()=>{
 const empty=createFixture({seed:[]});await empty.service.create({id:'empty'},empty.options);assert.equal(empty.state.flush,1);
 const lazy=createFixture();await lazy.service.create({id:'lazy'},lazy.options);assert.equal(lazy.state.flush,0);assert.equal(lazy.state.append,0);
});
test('failed seeded append closes the acquired handle',async()=>{
 const f=createFixture({seed:[{}],failAppend:true});await assert.rejects(f.service.create({id:'child'},f.options),/seed append failed/);
 assert.equal(f.state.close,1);
});
test('admission closes both before root work and after asynchronous lookup',async()=>{
 for(const denyAt of [1,2]){const f=createFixture({denyAt});await assert.rejects(f.service.create({id:'blocked'},{}),/deleted/);assert.equal(f.state.registered,0);}
});
test('dead lifetime stays inert before deletion guard; live deleted agent stays fenced',()=>{
 const code=method('dsh-agent-loop','ReactLoopAgent','wakeDriver');
 const agent=vm.runInNewContext('({'+code+'})',{});
 Object.assign(agent,{lifetimeSignal:AbortSignal.abort(),dshGoDeleting:true});assert.equal(agent.wakeDriver(),undefined);
 agent.lifetimeSignal=new AbortController().signal;assert.throws(()=>agent.wakeDriver(),/being deleted/);
});
test('maintenance and inbox reject new work once deletion starts',()=>{
 for(const name of ['runMaintenance','send']){
  const agent=vm.runInNewContext('({'+method('dsh-agent-loop','ReactLoopAgent',name)+'})',{});
  agent.dshGoDeleting=true;assert.throws(()=>agent[name](),/being deleted/);
 }
});
test('deletion disposer checks related and active state before teardown',async()=>{
 const factory=vm.runInNewContext('({'+method('dsh-agent-loop','AgentLoop','dshGoDisposeForDeletion')+'})',{});
 let disposed=0;const agent={session:{header:{origin:'subagent',delegationDepth:1}},phase:{kind:'idle'},dshGoDispose:async()=>{disposed++;}};
 factory.runtime={ctx:{agents:{get:()=>agent}}};
 await assert.rejects(factory.dshGoDisposeForDeletion('id'),error=>error.code==='session-related');
 agent.phase.kind='running';await assert.rejects(factory.dshGoDisposeForDeletion('id',{cascade:true}),error=>error.code==='session-active');
 assert.equal(disposed,0);agent.phase.kind='idle';await factory.dshGoDisposeForDeletion('id',{cascade:true});
 assert.equal(disposed,1);assert.equal(agent.dshGoDeleting,true);
});
test('projection snapshots hide deleted rows before touching cache state',()=>{
 const source=readFileSync(join(process.env.DELETION_MODULES,'dsh-session-projection-cache.mjs'),'utf8');
 const ast=parse(source,{ecmaVersion:'latest',sourceType:'module'});let className;
 simple(ast,{VariableDeclarator(node){if(node.init?.type==='ClassExpression'&&node.init.body.body.some(m=>m.key?.name==='cachedSnapshot'))className=node.id.name;}});
 const cache=vm.runInNewContext('({'+method('dsh-session-projection-cache',className,'cachedSnapshot')+'})',{});
 cache.ctx={get:()=>({dshGoDeletion:{deleted:()=>true}})};assert.equal(cache.cachedSnapshot({id:'gone'},[]),undefined);
});
