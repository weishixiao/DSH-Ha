import test from'node:test';import assert from'node:assert/strict';
const{executeToolBatch}=await import(process.env.LIFECYCLE_PIPELINE_URL);
const sim=Symbol.for('dsh.go.ohos.sim'),owner=Symbol.for('dsh.go.ohos.lifecycle');globalThis[sim]=true;test.after(()=>{delete globalThis[sim];delete globalThis[owner]});
function setup(t,{cancelGate=false,failDispatch=false}={}){
 const trace=[],events=[],controller=new AbortController(),gate=Promise.withResolvers(),entered=Promise.withResolvers();let dispatches=0;
 const agent={id:'fixture',session:{id:'session',append(type,data,options){const event={type,data,options,seq:events.length};events.push(event);trace.push(type);return event;}},ctx:{get(){},emit(){},on(){return()=>{};}}};
 const durable={turn:1,step:1,message:{role:'tool',content:[]},marker:'exact-durable-owner-data'};
 globalThis[owner]={async gate(id,signal){trace.push('gate');assert.equal(id,'session');entered.resolve();if(cancelGate){await new Promise((resolve,reject)=>{signal.addEventListener('abort',()=>reject(signal.reason),{once:true})})}else await gate.promise;},admit(){trace.push('admit');return true;},async prepared(){trace.push('prepared');},async withinCall(meta,work){trace.push('within');return work();},async run(meta,work){trace.push('run');return work();},async outcome(meta,result){trace.push('outcome');return durable;},async committed(){trace.push('committed');},failedGroup(){trace.push('failedGroup');}};
 t.after(()=>{gate.resolve();controller.abort();delete globalThis[owner]});
 const pipeline={tools:{dshGoCompanionResults:undefined},ctx:{get(){},dshGoCompanionResults:undefined},executionMode:()=>({kind:'parallel'}),async prepare(exec){trace.push('prepare');return{kind:'dispatch',exec}},async dispatch(){dispatches++;trace.push('dispatch');if(failDispatch)throw Error('synthetic provider failure');return{result:{content:[],isError:false}}},async complete(exec,outcome){trace.push('complete');return outcome.result}};
 const pending=()=>executeToolBatch({calls:[{id:'call',name:'effect',arguments:'{}'}],agent,log:{turn:1,step:1},signal:controller.signal},pipeline,()=>1);
 return{trace,events,controller,gate,entered,pending,dispatches:()=>dispatches,durable};
}
test('actual public scheduler gates before tool-call and preserves durable outcome/source identity',async t=>{
 const f=setup(t);const pending=f.pending();await f.entered.promise;assert.deepEqual(f.events,[]);assert.equal(f.dispatches(),0);f.gate.resolve();const result=await pending;
 assert.equal(result.results.length,1);assert.equal(f.dispatches(),1);assert.deepEqual(f.events.map(e=>e.type),['tool/call','tool/result']);assert.equal(f.events[1].data,f.durable);assert.deepEqual(f.events[1].options.sourceEventSeqs,[f.events[0].seq]);assert(f.trace.indexOf('outcome')<f.trace.indexOf('tool/result'));assert(f.trace.indexOf('committed')>f.trace.indexOf('tool/result'));
});
test('actual public scheduler cancellation during admission never dispatches or claims tool-call',async t=>{
 const f=setup(t,{cancelGate:true});const pending=f.pending();await f.entered.promise;const reason=Error('caller cancel');f.controller.abort(reason);await assert.rejects(pending);assert.equal(f.dispatches(),0);assert.deepEqual(f.events,[]);assert(f.trace.includes('failedGroup'));
});
test('actual public scheduler provider failure reports failedGroup and preserves error cause',async t=>{
 const f=setup(t,{failDispatch:true});const pending=f.pending();await f.entered.promise;f.gate.resolve();await assert.rejects(pending,e=>e.message.includes('Tool batch')&&e.cause?.message==='synthetic provider failure');assert.equal(f.dispatches(),1);assert(f.trace.includes('failedGroup'));assert.equal(f.events.filter(e=>e.type==='tool/result').length,0);
});
