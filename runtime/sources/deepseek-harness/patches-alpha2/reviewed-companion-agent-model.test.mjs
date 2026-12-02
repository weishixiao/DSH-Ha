// Owner-bridge Agent input contract, not actual AgentLoop/phone initiator scope.
// Real Context/LlmRuntime/AgentRegistry and DeepSeek parse synthetic fetch SSE.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createFixture, textResponse, sseResponse } from '../../../tests/fixtures/companion-recall-engine.mjs';
async function handle(f,provider=f.route.provider){return f.ctx.llm.prepareCompanionAuxiliaryCall({provider,model:f.route.model,maxTokens:64},new AbortController().signal,{guard(){},observe(){}});}
function inputs(f){return {system:'OWNER_AGENT_SYSTEM',messages:[f.engine.llm.createUserMessage({source:{kind:'user'},content:[{type:'text',text:'ORIGINAL_AGENT_INPUT'}]})],tools:[{name:'return_only',description:'Return a call, never execute it',parameters:{type:'object',properties:{value:{type:'integer'}}}}]};}

test('public capability and Agent handle clone/freeze caller input and capture complete response', {timeout:20000},async t=>{
 const f=await createFixture({prefix:process.env.DSH_PREFIX,withRecall:false});t.after(()=>f.dispose());
 const capability=f.ctx.llm.companionAuxiliaryCapability(f.route.provider);
 assert.deepEqual(capability.agent,{v:1,tools:'return-only',streaming:true});assert(Object.isFrozen(capability));assert(Object.isFrozen(capability.agent));
 const call=await handle(f);assert(Object.isFrozen(call));assert.equal(call.agentMessage,undefined);
 const value=structuredClone(inputs(f));const stream=call.stream(value);assert.equal(Object.isFrozen(value.messages[0].content[0]),false,'Agent capture must not freeze caller-owned input');value.messages[0].content[0].text='MUTATED';value.tools[0].description='MUTATED';
 const chunks=await Array.fromAsync(stream);assert.equal(chunks.at(-1).reason.kind,'stop');assert.equal(f.requests.length,1);
 assert(JSON.stringify(f.requests[0].body).includes('ORIGINAL_AGENT_INPUT'));assert(!JSON.stringify(f.requests[0].body).includes('MUTATED'));
 assert.deepEqual(call.agentMessage.content,[{type:'text',text:'Synthetic fixture reply'}]);assert(Object.isFrozen(call.agentMessage));
 assert.equal(call.agentMessage.source.provider,f.route.provider);assert.equal(call.agentMessage.source.model,f.route.model);
 assert.throws(()=>call.stream(value),error=>error.code==='INVALID_PREPARED_CALL');
});

test('real DeepSeek tool response is return-only and rejects mixed Agent input before dispatch', {timeout:20000},async t=>{
 let executed=0;
 const f=await createFixture({prefix:process.env.DSH_PREFIX,withRecall:false,transport:()=>sseResponse([
  {type:'message_start',message:{usage:{input_tokens:5,output_tokens:0}}},
  {type:'content_block_start',index:0,content_block:{type:'tool_use',id:'returned-call',name:'return_only',input:{}}},
  {type:'content_block_delta',index:0,delta:{type:'input_json_delta',partial_json:'{"value":1}'}},
  {type:'content_block_stop',index:0},{type:'message_delta',delta:{stop_reason:'tool_use'},usage:{output_tokens:3}},{type:'message_stop'}
 ])});t.after(()=>f.dispose());
 f.ctx.tools.register({name:'return_only',description:'never run',parameters:{type:'object',properties:{}},output:{schema:{type:'string'},render:()=>[]},execute(){executed++;return 'wrong';}});
 for(const extra of [{input:'mixed'},{screenImage:{mediaType:'image/jpeg'}},{tools:undefined}]){
  const rejected=await handle(f);assert.throws(()=>rejected.stream({...inputs(f),...extra}),error=>error.code==='INVALID_PREPARED_CALL');
 }
 assert.equal(f.requests.length,0);
 const call=await handle(f);const chunks=await Array.fromAsync(call.stream(inputs(f)));
 assert.equal(chunks.at(-1).reason.kind,'tool-calls');assert.equal(executed,0);
 assert.deepEqual(call.agentMessage.content,[{type:'tool-call',id:'returned-call',name:'return_only',arguments:'{"value":1}'}]);
});

test('real assembler requires explicit terminal finish and complete unique valid tool calls', {timeout:20000},async t=>{
 const f=await createFixture({prefix:process.env.DSH_PREFIX,withRecall:false});t.after(()=>f.dispose());
 // Adapter transport boundary emits modeled Harness chunks; assembler/validation
 // remain the actual installed runtime. Not a provider decoder proof.
 class FixtureAdapter extends f.engine.llm.LlmAdapter{
  constructor(chunks){super();this.chunks=chunks;}
  async prepareCall(provider,model){return {model:{provider,id:model,name:'Synthetic assembler boundary',context:{contextWindow:8192},inputModalities:['text'],maxTokens:128},stream:()=>this.generate()};}
  async *generate(){yield* this.chunks;}
 }
 const block={type:'tool-call',id:'valid',name:'return_only',arguments:'{}'};
 const sequence=(calls,reason)=>calls.flatMap((b,index)=>[{type:'block-start',index,blockType:'tool-call'},{type:'block-end',index,block:b}]).concat(reason?[{type:'finish',reason:{kind:reason}}]:[]);
 let counter=0;
 for(const [label,chunks,invalid] of [
  ['no finish',sequence([block]),false],
  ['length finish',sequence([block],'max-tokens'),false],
  ['blank name',sequence([{...block,name:''}],'tool-calls'),true],
  ['invalid JSON',sequence([{...block,arguments:'['}],'tool-calls'),true],
  ['array JSON',sequence([{...block,arguments:'[]'}],'tool-calls'),true],
  ['duplicate IDs',sequence([block,block],'tool-calls'),true],
  ['stop with calls',sequence([block],'stop'),true],
 ]){
  const provider='model-shape-'+counter++;f.ctx.llm.registerAdapter([provider],new FixtureAdapter(chunks));
  const capability=f.ctx.llm.companionAuxiliaryCapability(provider);assert.deepEqual(capability.agent,{v:1,tools:'return-only',streaming:true});
  const call=await handle(f,provider);const consuming=Array.fromAsync(call.stream(inputs(f)));
  if(invalid)await assert.rejects(consuming,error=>error.code==='INVALID_AGENT_RESPONSE',label);else await consuming;
  assert.equal(call.agentMessage,undefined,label);
 }
});
