import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import vm from 'node:vm';
assert(process.env.DSH_PREFIX&&process.env.INPUT_RECOVERY_MODULE);
const require=createRequire(join(process.env.DSH_PREFIX,'package.json'));
const {z}=require('zod');const {parse}=require('acorn');const {simple}=require('acorn-walk');
const source=readFileSync(process.env.INPUT_RECOVERY_MODULE,'utf8');
const start=source.indexOf('//#region lib/types/inbox.js'),end=source.indexOf('//#endregion',start);assert(start>=0&&end>start);
const api=vm.runInNewContext(source.slice(start,end)+'\n({ReactLoopInbox,inboxProjectionDefinition})',{z$1:z});
function fixture(){
 let state=api.inboxProjectionDefinition.init();const events=[];let seq=0,fail=false;
 const session={append(type,data){if(fail)throw new Error('append failure');const event={type,data:structuredClone(data),seq:seq++};state=api.inboxProjectionDefinition.stateSchema.parse(api.inboxProjectionDefinition.apply(state,event));events.push(event);return event;}};
 const inbox=new api.ReactLoopInbox(()=>state,session,{emit(){}});
 return {inbox,session,events,state:()=>state,fail:()=>{fail=true;},restore:()=>{fail=false;}};
}
const message=id=>({id,source:{kind:'user',rpcId:'rpc-'+id},content:[]});
const ids=values=>Array.from(values,x=>x.id);
test('claim recovers unadmitted input into original target and order exactly once',()=>{
 const f=fixture();f.inbox.append('next-step',message('step'));f.inbox.append('next-turn',message('turn'));f.inbox.claim('next-turn',1);
 assert.deepEqual(ids(f.inbox.claimed),['step','turn']);assert.equal(f.inbox.hasPending,false);
 assert.equal(f.inbox.recover(),true);assert.deepEqual(ids(f.inbox.nextStep),['step']);assert.deepEqual(ids(f.inbox.nextTurn),['turn']);
 assert.equal(f.inbox.recover(),false);assert.equal(f.inbox.claimed.length,0);
});
test('admission consumes only its matching claim',()=>{
 const f=fixture();f.inbox.append('next-step',message('a'));f.inbox.append('next-step',message('b'));f.inbox.claim('next-step',1);
 f.session.append('user/message',message('a'));assert.deepEqual(ids(f.inbox.claimed),['b']);f.inbox.recover();assert.deepEqual(ids(f.inbox.nextStep),['b']);
});
test('cancel and explicit filter settlement never restore deliberately discarded input',()=>{
 const f=fixture();f.inbox.append('next-step',message('cancel'));f.inbox.clear();assert.equal(f.inbox.recover(),false);
 f.inbox.append('next-step',message('filter'));f.inbox.claim('next-step',1);f.inbox.settle(['filter']);assert.equal(f.inbox.recover(),false);
});
test('append failure leaves durable claim available for a later recovery attempt',()=>{
 const f=fixture();f.inbox.append('next-turn',message('a'));f.inbox.claim('next-turn',1);f.fail();assert.throws(()=>f.inbox.recover(),/append failure/);
 assert.deepEqual(ids(f.inbox.claimed),['a']);f.restore();assert.equal(f.inbox.recover(),true);assert.deepEqual(ids(f.inbox.nextTurn),['a']);
});
for(const reason of ['error','aborted'])test(`terminal ${reason} preserves unadmitted claim`,()=>{
 const f=fixture();f.inbox.append('next-step',message('a'));f.inbox.claim('next-step',1);f.session.append('turn/end',{reason:{kind:reason}});assert.equal(f.inbox.claimed.length,1);
});
for(const reason of ['completed','blocked','max-tokens'])test(`terminal ${reason} settles claims`,()=>{
 const f=fixture();f.inbox.append('next-step',message('a'));f.inbox.claim('next-step',1);f.session.append('turn/end',{reason:{kind:reason}});assert.equal(f.inbox.claimed.length,0);
});
test('wire view excludes private inFlight and cold replay keeps recoverable input',()=>{
 const f=fixture();f.inbox.append('next-step',message('a'));f.inbox.claim('next-step',1);
 assert.deepEqual(Object.keys(api.inboxProjectionDefinition.wire.view(f.state())).sort(),['next-step','next-turn']);
 const cold=f.events.reduce(api.inboxProjectionDefinition.apply,api.inboxProjectionDefinition.init());assert.equal(cold.inFlight[0].message.id,'a');
});
const controller=readFileSync(join(process.env.DSH_PREFIX,'node_modules/@deepseek-ai/dsh-api-session-controller/lib/index.js'),'utf8');
let receiptMethod;simple(parse(controller,{ecmaVersion:'latest',sourceType:'module'}),{MethodDefinition(node){if(node.key.name==='hasPromptRequest')receiptMethod=controller.slice(node.start,node.end);}});assert(receiptMethod);
function receiptFixture(events,inherited=0){
 const scans=[];const session={seq:events.length,inheritedEventCount:inherited,snapshotEvents(offset){scans.push(offset);return events.slice(offset);}};
 const service=vm.runInNewContext('({'+receiptMethod+'})',{SessionLogOffset:n=>n});service.promptReceipts=new WeakMap();return {service,session,scans};
}
test('upstream durable receipt recognizes removed/claimed input with no inbox scan and no repeat history read',()=>{
 const m=message('held');const f=receiptFixture([{type:'agent/inbox/spliced',seq:0,data:{inserted:[m]}},{type:'agent/inbox/spliced',seq:1,data:{inserted:[],removedCount:1}}]);
 assert.equal(f.service.hasPromptRequest(f.session,'rpc-held'),true);assert.equal(f.service.hasPromptRequest(f.session,'rpc-held'),true);assert.equal(f.scans.length,1);
});
test('upstream receipt preserves retry identity and excludes inherited prefix receipts',()=>{
 const f=receiptFixture([{type:'user/message',seq:0,data:message('parent')},{type:'agent/inbox/spliced',seq:1,data:{inserted:[{id:'retry',source:{kind:'retry',rpcId:'retry-rpc'}}]}}],1);
 assert.equal(f.service.hasPromptRequest(f.session,'rpc-parent'),false);assert.equal(f.service.hasPromptRequest(f.session,'retry-rpc'),true);
});
