// Real LlmRuntime/DeepSeek auxiliary API plus actual AgentLoop ordinary positive.
// Only HTTP and image/file upload metadata are controlled transport boundaries.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createFixture, textResponse } from '../../../tests/fixtures/companion-recall-engine.mjs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
const deepseek=await import(pathToFileURL(join(process.env.DSH_PREFIX,'node_modules/@deepseek-ai/dsh-llm-deepseek/lib/index.js')));
assert.equal(typeof deepseek.RequestFiles,'function','exact target must expose real RequestFiles through memory-only append');
assert.equal(typeof deepseek.RequestFiles.prototype.retry,'function','real retry method must exist');
async function auxiliary(f,signal){
  const events=[];let guards=0;
  const handle=await f.ctx.llm.prepareCompanionAuxiliaryCall({provider:f.route.provider,model:f.route.model,maxTokens:64},signal,
    {guard(){guards++;},observe(event){events.push(event);}});
  return {events,get guards(){return guards;},stream:()=>handle.stream({system:'SYNTHETIC_FIXED_SYSTEM',input:'SYNTHETIC_AUX_INPUT'})};
}
const collect=async stream=>Array.fromAsync(stream);

test('auxiliary bypasses the actual throwing prepareExtensions dependency and emits raw observations', {timeout:20000},async t=>{
  let extensions=0;
  const f=await createFixture({prefix:process.env.DSH_PREFIX,withRecall:false,
    deepseekDependencies:{prepareExtensions(){extensions++;throw Error('sentinel: real dependency must be bypassed');}}});
  t.after(()=>f.dispose());
  const call=await auxiliary(f,new AbortController().signal);const chunks=await collect(call.stream());
  assert.equal(extensions,0);assert.equal(f.requests.length,1);assert(call.guards>0);
  assert.deepEqual(call.events.map(e=>e.type),['dispatch','http','usage','stop','usage','complete']);
  assert.deepEqual(call.events.filter(e=>e.type==='usage').map(e=>e.raw),[{input_tokens:5,output_tokens:0},{output_tokens:3}]);
  assert.equal(chunks.at(-1).reason.kind,'stop');
  assert.deepEqual(chunks.at(-2).usage.reported,{inputTokens:5,outputTokens:3});
  assert.equal(f.requests[0].body.tools,undefined);assert.equal(f.requests[0].sessionId,null);
  assert.deepEqual(f.requests[0].body.messages,[{role:'user',content:[{type:'text',text:'SYNTHETIC_AUX_INPUT'}]}]);
});

test('aux stale-file error skips real RequestFiles.retry while ordinary image path retries with two POSTs', {timeout:20000},async t=>{
  const attachment={attachmentId:'sha256:synthetic-image',width:2,height:2,mediaType:'image/png'};
  const version={attachment,variantId:'synthetic-variant',bytes:4,data:new Uint8Array([1,2,3,4]),width:2,height:2,mediaType:'image/png',hasAlpha:false};
  let uploads=0,retries=0,ordinary=false,ordinaryPost=0;const invalidated=[];
  const original=deepseek.RequestFiles.prototype.retry;
  t.mock.method(deepseek.RequestFiles.prototype,'retry',function(...args){retries++;return original.apply(this,args);});
  const f=await createFixture({prefix:process.env.DSH_PREFIX,withRecall:false,
    deepseekOptions:{models:[{id:'c750-fixture-model',inputModalities:['text','image'],contextWindow:8192,maxTokens:128}]},
    deepseekDependencies:{resolveAttachments:()=>({async readImageRequest(ref,target){assert.deepEqual(ref,attachment);assert.equal(target.width,2);return version;}}),
      resolveFiles:()=>({async ensureUploaded(){return {record:{fileId:++uploads===1?'file-old':'file-new'}};},async invalidate(value){invalidated.push(value);}})},
    transport:()=>!ordinary||++ordinaryPost===1?new Response(JSON.stringify({error:{type:'invalid_request_error',message:'file_id file-old not found'}}),{status:400,headers:{'content-type':'application/json'}}):textResponse('Ordinary recovered')});
  t.after(()=>f.dispose());
  const call=await auxiliary(f,new AbortController().signal);
  await assert.rejects(collect(call.stream()),error=>error instanceof f.engine.llm.LlmError&&error.code==='INVALID_REQUEST');
  assert.equal(retries,0,'auxiliary must not enter real retry');assert.equal(f.requests.length,1);
  assert.deepEqual(call.events.map(e=>e.type),['dispatch','http']);assert.equal(call.events[1].status,400);
  ordinary=true;const {agent}=await f.createAgent('AUX_ORDINARY_POSITIVE');
  agent.followup(f.engine.llm.createUserMessage({source:{kind:'user',rpcId:'ordinary-positive'},content:[{type:'text',text:'ORDINARY_IMAGE'},{type:'image',attachment}]}));
  await agent.whenIdle();
  assert(retries>=1,'same real retry spy must observe ordinary stale recovery');assert.equal(ordinaryPost,2);assert.equal(f.requests.length,3);assert.equal(uploads,2);
  assert.deepEqual(invalidated,[[{variantId:'synthetic-variant',fileId:'file-old'}]]);
  assert(JSON.stringify(f.requests[1].body).includes('file-old'));assert(JSON.stringify(f.requests[2].body).includes('file-new'));
  const events=agent.session.snapshotEvents(f.engine.session.SessionLogOffset(0));
  assert.equal(events.findLast(e=>e.type==='turn/end').data.reason.kind,'completed');
  assert(JSON.stringify(events).includes('Ordinary recovered'));
});

test('auxiliary cancellation starts one actual fetch then aborts its signal with terminal ABORTED', {timeout:20000},async t=>{
  const entered=Promise.withResolvers();let fetchSignal;
  const f=await createFixture({prefix:process.env.DSH_PREFIX,withRecall:false,
    transport(request){fetchSignal=request.init.signal;entered.resolve();return new Promise((resolve,reject)=>{
      if(fetchSignal.aborted)return reject(fetchSignal.reason);fetchSignal.addEventListener('abort',()=>reject(fetchSignal.reason),{once:true});
    });}});
  t.after(()=>f.dispose());const controller=new AbortController();const call=await auxiliary(f,controller.signal);
  const outcome=collect(call.stream()).then(chunks=>({chunks}),error=>({error}));
  await entered.promise;assert.equal(f.requests.length,1);assert.equal(fetchSignal.aborted,false);
  assert.equal(call.events.filter(e=>e.type==='dispatch').length,1);controller.abort(new Error('synthetic explicit cancel after fetch'));
  const result=await outcome;assert(result.error instanceof f.engine.llm.LlmError);assert.equal(result.error.code,'ABORTED');
  assert.equal(fetchSignal.aborted,true);assert.equal(f.requests.length,1);assert.equal(result.chunks,undefined);
});

// Additional reviewed AUX boundary cases; the original first three remain unchanged.
async function prepare(f,signal){
  const events=[];let guards=0;
  const handle=await f.ctx.llm.prepareCompanionAuxiliaryCall({provider:f.route.provider,model:f.route.model,maxTokens:64},signal,
    {guard(){guards++;},observe(e){events.push(e);}});
  return {events,get guards(){return guards;},stream:()=>handle.stream({system:'FIXED_AUX_SYSTEM',input:'FIXED_AUX_INPUT'})};
}

test('actual auth dependency failure is a precise LlmError before any physical dispatch', {timeout:20000},async t=>{
  let calls=0,sentinel;
  const f=await createFixture({prefix:process.env.DSH_PREFIX,withRecall:false,
    deepseekDependencies:{async resolveAuth(){calls++;throw sentinel;}}});
  t.after(()=>f.dispose());sentinel=new f.engine.llm.LlmError('synthetic missing credential','MISSING_CREDENTIAL');
  const call=await prepare(f,new AbortController().signal);
  await assert.rejects(collect(call.stream()),error=>error===sentinel&&error instanceof f.engine.llm.LlmError&&error.code==='MISSING_CREDENTIAL');
  assert.equal(calls,1);assert.equal(f.requests.length,0);assert.deepEqual(call.events,[]);assert(call.guards>=2);
});

test('registration changed during actual auth await rejects stale before fetch', {timeout:20000},async t=>{
  const entered=Promise.withResolvers(),release=Promise.withResolvers();let authCalls=0;
  const f=await createFixture({prefix:process.env.DSH_PREFIX,withRecall:false,
    deepseekDependencies:{async resolveAuth(){authCalls++;entered.resolve();await release.promise;return {headers:{authorization:'synthetic-test-only'}};}}});
  t.after(()=>f.dispose());t.after(()=>release.resolve());
  const provider='AUX_REGISTRATION_OWNED';const registration=f.ctx.llm.registerAdapter([provider],f.provider);
  const events=[];const handle=await f.ctx.llm.prepareCompanionAuxiliaryCall({provider,model:f.route.model,maxTokens:64},new AbortController().signal,{guard(){},observe(e){events.push(e);}});
  const call={events,stream:()=>handle.stream({system:'FIXED_AUX_SYSTEM',input:'FIXED_AUX_INPUT'})};
  const outcome=collect(call.stream()).then(chunks=>({chunks}),error=>({error}));
  await entered.promise;assert.equal(f.requests.length,0);
  const before=f.ctx.llm.adapters.get(provider);
  registration.replace([provider]);
  assert.notEqual(f.ctx.llm.adapters.get(provider),before,'actual public replacement changes registration identity');
  release.resolve();const result=await outcome;
  assert(result.error instanceof f.engine.llm.LlmError);assert.equal(result.error.code,'COMPANION_AUXILIARY_STALE');
  assert.equal(authCalls,1);assert.equal(f.requests.length,0);assert.deepEqual(call.events,[]);assert.equal(result.chunks,undefined);
});

test('abort after prepare but before stream preserves exact reason and performs no auth or fetch', {timeout:20000},async t=>{
  let authCalls=0;
  const f=await createFixture({prefix:process.env.DSH_PREFIX,withRecall:false,
    deepseekDependencies:{async resolveAuth(){authCalls++;return {headers:{authorization:'synthetic-test-only'}};}}});
  t.after(()=>f.dispose());const controller=new AbortController();const call=await prepare(f,controller.signal);
  const reason=new f.engine.llm.LlmError('synthetic cancel before stream','ABORTED');controller.abort(reason);
  assert.throws(()=>call.stream(),error=>error===reason&&error.code==='ABORTED');
  assert.equal(authCalls,0);assert.equal(f.requests.length,0);assert.deepEqual(call.events,[]);
});
