// Actual Context/Session/AgentRegistry/AgentLoop/LlmRuntime/DeepSeek and bridge.
// Only fetch is synthetic and restricted by createFixture to its random endpoint.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createFixture, textResponse } from '../../../tests/fixtures/companion-recall-engine.mjs';

for (const mode of ['success', 'http-error', 'cancel']) {
  test(`real AgentLoop chat receipt ${mode}`, { timeout: 20000, concurrency: false }, async t => {
    const entered = Promise.withResolvers();
    let fetchSignal;
    const f = await createFixture({prefix:process.env.DSH_PREFIX,withRecall:false,
      transport(request) {
        fetchSignal=request.init.signal;entered.resolve(request);
        if(mode==='success')return textResponse('Synthetic actual agent reply');
        if(mode==='http-error')return new Response(JSON.stringify({error:{type:'api_error',message:'Synthetic server failure'}}),{status:500,headers:{'content-type':'application/json'}});
        return new Promise((resolve,reject)=>{
          if(fetchSignal.aborted)return reject(fetchSignal.reason);
          fetchSignal.addEventListener('abort',()=>reject(fetchSignal.reason),{once:true});
        });
      }});
    t.after(()=>f.dispose());
    assert.equal(f.ctx.llm.dshGoCompanionChatUsage,true);
    const {agent}=await f.createAgent('CHAT_PRIVATE_'+mode);
    const instanceId=f.promptContext.info(agent).instanceId;
    const requestId='chat-receipt-'+mode;
    const prepared=f.promptContext.prepare(agent,{v:1,instanceId,sessionId:agent.id,requestId,events:[],
      phoneMemory:{archiveId:'SYNTHETIC_ARCHIVE',controlRevision:0,historyAfterSeq:0,
        block:'{"type":"companion_memory","version":2,"scope":"real","items":[]}'}});
    assert.equal(prepared.chatUsage,true);
    agent.followup(f.engine.llm.createUserMessage({source:{kind:'user',rpcId:requestId},content:[{type:'text',text:'SYNTHETIC_HUMAN'}]}));
    if(mode==='cancel'){
      await entered.promise;
      assert.equal(fetchSignal.aborted,false);
      agent.cancel({kind:'user'});
    }
    await agent.whenIdle();
    const snapshot=f.promptContext.usageSnapshot({instanceId,sessionId:agent.id,requestId});
    t.diagnostic(JSON.stringify({mode,requests:f.requests.length,snapshot}));
    assert.equal(f.requests.length,1);
    assert.equal(snapshot.observedAdapterCalls,1);
    assert.equal(snapshot.physicalRequests,1);
    assert.equal(snapshot.receipts.length,1);
    const receipt=snapshot.receipts[0];
    assert.equal(receipt.observation,'fetch-invoked');
    if(mode==='success'){
      assert.equal(snapshot.state,'settled');assert.equal(snapshot.complete,true);
      assert.deepEqual(receipt.usage.start_usage,{input_tokens:5,output_tokens:0});
      assert.deepEqual(receipt.usage.final_usage,{output_tokens:3});
      assert.equal(receipt.terminal,'complete');
    }else if(mode==='http-error'){
      assert.equal(receipt.httpStatus,500);assert.equal(receipt.terminal,'http_error');
    }else{
      assert.equal(fetchSignal.aborted,true);assert.equal(receipt.terminal,'cancelled');
    }
    const events=agent.session.snapshotEvents(f.engine.session.SessionLogOffset(0));
    assert(!JSON.stringify(events).includes(receipt.receiptId));
    assert(!JSON.stringify(events).includes('SYNTHETIC_ARCHIVE'));
  });
}
