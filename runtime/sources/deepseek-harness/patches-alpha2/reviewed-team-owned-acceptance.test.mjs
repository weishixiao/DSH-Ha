// Actual candidate prototype/helpers with bounded persistence peers only.
// Not a full Manager, POSIX cold-resume or native persistence proof.
import test from 'node:test';import assert from 'node:assert/strict';
const {ownedMessageAccepted,historicallyOwnedMessageAccepted,recoverableOwnedInput,initialMessageFromParent,recoverOwnedInput,SubagentManager,snapshotSubagentDescriptor}=await import(process.env.TEAM_URL);
const message=(id,source={kind:'agent-message',form:'relay',senderSessionId:'parent'})=>({id,role:'user',source,content:[{type:'text',text:'task'}]});
const splice=(inserted=[],removedCount=0,extra={})=>({type:'agent/inbox/spliced',data:{target:'next-turn',start:0,removedCount,inserted,...extra}});
function child(events,flush){const nextTurn=[],nextStep=[];const session={inheritedEventCount:0,snapshotEvents:()=>events,append(type,data){events.push({type,data});(data.target==='next-turn'?nextTurn:nextStep).splice(data.start,data.removedCount,...data.inserted);}};const ctx={get:()=>({}),sessions:{flush}};return {ctx,session,inbox:{nextTurn,nextStep}};}
test('actual submitMaterialized delays catalog and receipt until child persistence then exact owned ID acceptance',async()=>{
 const gate=Promise.withResolvers(),log=[],m=message('original');const c=child([splice([m])],async()=>{log.push('flush');await gate.promise;return true;});const activation={kind:'local',handle:{agent:c}};
 const peer={submitAdmitted(){log.push('admit');return m.id;},accept(){log.push('accept');},async dispose(){log.push('dispose');}};
 let returned=false;const pending=SubagentManager.prototype.submitMaterialized.call(peer,activation,m.content,{},null,()=>log.push('catalog')).then(x=>{returned=true;return x;});await Promise.resolve();assert.deepEqual(log,['admit','flush']);assert.equal(returned,false);gate.resolve();assert.equal(await pending,'original');assert.deepEqual(log,['admit','flush','catalog','accept']);
});
test('actual initial commit flush false or rejection publishes no catalog and rolls back; ordinary send adds no flush',async()=>{
 for(const failure of [false,Error('IO failure')]){const log=[],m=message('original');const c=child([splice([m])],async()=>{log.push('flush');if(failure instanceof Error)throw failure;return failure;});const peer={submitAdmitted:()=>m.id,accept(){log.push('accept');},async dispose(){log.push('dispose');}};
 await assert.rejects(SubagentManager.prototype.submitMaterialized.call(peer,{kind:'local',handle:{agent:c}},m.content,{},null,()=>log.push('catalog')),e=>e.code==='PERSISTENCE_UNAVAILABLE');assert.deepEqual(log,['flush','dispose']);}
 const m=message('ordinary'),c=child([],()=>assert.fail('ordinary send must not flush'));let accepted=0;const peer={submitAdmitted:()=>m.id,accept(){accepted++;},dispose:async()=>{}};assert.equal(await SubagentManager.prototype.submitMaterialized.call(peer,{kind:'local',handle:{agent:c}},m.content,{},null),'ordinary');assert.equal(accepted,1);
});
test('actual own acceptance excludes inherited and wrong parent relay; legacy user remains accepted',()=>{
 const own=message('own'),wrong=message('wrong',{kind:'agent-message',form:'relay',senderSessionId:'other'});const inherited=splice([message('inherited')]);const events=[inherited,splice([own,wrong])];assert.equal(ownedMessageAccepted(events,1,m=>m.id==='inherited'),false);assert.equal(ownedMessageAccepted(events,1,m=>initialMessageFromParent(m,'parent')),true);assert.equal(initialMessageFromParent(wrong,'parent'),false);assert.equal(initialMessageFromParent(message('forged',{kind:'agent-message',form:'notice',senderSessionId:'parent'}),'parent'),false);assert.equal(initialMessageFromParent(message('legacy',{kind:'user'}),'parent'),true);
});
test('actual full-log fold preserves claims original object, and excludes canceled settled and terminal claims',()=>{
 const m=message('original');const events=[splice([m]),splice([],1)];assert.equal(recoverableOwnedInput(events,0)[0].message,m);
 for(const e of [{type:'user/message',data:m},splice([],0,{settledIds:[m.id]}),{type:'turn/end',data:{reason:{kind:'blocked'}}},{type:'turn/end',data:{reason:{kind:'completed'}}},{type:'turn/end',data:{reason:{kind:'max-tokens'}}}])assert.equal(recoverableOwnedInput([...events,e],0).length,0);
 assert.equal(recoverableOwnedInput([splice([m]),splice([],1,{outcome:'canceled'})],0).length,0);
});
test('actual unpublished recovery inserts original once then flushes; repeated recovery has zero extra insert',async()=>{
 const m=message('original');const events=[splice([m]),splice([],1)];let flush=0;const c=child(events,async()=>{flush++;return true;});await recoverOwnedInput(c.ctx,c);assert.equal(c.inbox.nextTurn[0],m);assert.equal(flush,1);const n=events.length;await recoverOwnedInput(c.ctx,c);assert.equal(events.length,n);assert.equal(flush,1);
 const admitted=child([splice([m]),splice([],1),{type:'user/message',data:m}],()=>assert.fail('no insertion no flush'));await recoverOwnedInput(admitted.ctx,admitted);assert.equal(admitted.inbox.nextTurn.length,0);
});
test('offline caller initial receipt stays non-durable and original ID; forged relay never satisfies owned restore acceptance',async()=>{
 const m=message('offline-original');const c=child([splice([m])],()=>assert.fail('offline caller must not require durability'));
 c.ctx.get=()=>undefined;const order=[];const peer={submitAdmitted:()=>m.id,accept(){order.push('accept');},dispose:async()=>assert.fail('offline success must not roll back')};
 const id=await SubagentManager.prototype.submitMaterialized.call(peer,{kind:'local',handle:{agent:c}},m.content,{},null,()=>order.push('catalog'));
 assert.equal(id,'offline-original');assert.deepEqual(order,['catalog','accept']);
 const forged=message('forged',{kind:'agent-message',form:'relay',senderSessionId:'sibling'});
 for(const events of [[splice([forged])],[splice([forged]),splice([],1)],[{type:'user/message',data:forged}]])assert.equal(ownedMessageAccepted(events,0,m=>initialMessageFromParent(m,'parent')),false);
});
test('actual recovery flush failure escapes setup boundary and cannot masquerade as successful initialization',async()=>{
 const m=message('original');const c=child([splice([m]),splice([],1)],async()=>{throw Error('flush failed');});await assert.rejects(recoverOwnedInput(c.ctx,c),e=>e.code==='PERSISTENCE_UNAVAILABLE');
});
test('historical own parent claims survive settlement without making canceled never-claimed or inherited input acceptance',()=>{
 const original=message('original'),accept=(events,boundary=0)=>historicallyOwnedMessageAccepted(events,boundary,m=>initialMessageFromParent(m,'parent'));
 for(const kind of ['blocked','completed','max-tokens']){const events=[splice([original]),splice([],1),{type:'turn/end',data:{reason:{kind}}}];assert.equal(accept(events),true);assert.equal(recoverableOwnedInput(events,0).length,0);}
 assert.equal(accept([splice([original]),splice([],1,{outcome:'canceled'})]),false);
 assert.equal(accept([{type:'turn/end',data:{reason:{kind:'blocked'}}}]),false);
 assert.equal(accept([splice([original]),splice([],1),{type:'turn/end',data:{reason:{kind:'blocked'}}}],2),false);
 const inherited=[splice([original]),splice([],1)];assert.equal(accept([...inherited,splice([original]),splice([],1,{outcome:'canceled'})],2),false);
 for(const source of [{kind:'agent-message',form:'relay',senderSessionId:'other'},{kind:'agent-message',form:'notice',senderSessionId:'parent'}]){const wrong=message('wrong',source);assert.equal(accept([splice([wrong]),splice([],1),{type:'turn/end',data:{reason:{kind:'blocked'}}}]),false);}
 assert.equal(accept([{type:'user/message',data:original},{type:'turn/end',data:{reason:{kind:'blocked'}}}]),true);
});
test('actual restoreTarget permits settled parent claim without reviving it and rejects canceled never-claimed provenance',async()=>{
 const original=message('original'),signal=new AbortController().signal,descriptor={type:'subagent/descriptor',data:snapshotSubagentDescriptor({mode:'continuable',provider:'spawn',label:'cold child'})};
 const claimed=[descriptor,splice([original]),splice([],1)];
 for(const [suffix,accepted]of [[[{type:'turn/end',data:{reason:{kind:'blocked'}}}],true],[[{type:'turn/end',data:{reason:{kind:'aborted'}}}],true]]){const events=[...claimed,...suffix];let materialized=0;const source={events,inheritedEventCount:0,header:{parentSession:'parent'},[Symbol.dispose](){}};const peer={trackStartup:async(root,signal,run)=>run(signal),observeContinuation:async()=>source,assertAdmitting(){},resolveCreationAncestry:async()=>({ancestors:['parent'],path:'child'}),materialize:async()=>{materialized++;return 'restored';}};await assert.doesNotReject(async()=>assert.equal(await SubagentManager.prototype.restoreTarget.call(peer,{},'child',signal),'restored'));assert.equal(materialized,1);assert.equal(historicallyOwnedMessageAccepted(events,0,m=>initialMessageFromParent(m,'parent')),accepted);if(suffix[0].data.reason.kind==='blocked'){const c=child(events,()=>assert.fail('settled claim must not be reinserted or flushed'));await recoverOwnedInput(c.ctx,c);assert.equal(c.inbox.nextTurn.length,0);}}
 const canceled=[descriptor,splice([original]),splice([],1,{outcome:'canceled'}),{type:'turn/end',data:{reason:{kind:'blocked'}}}];const source={events:canceled,inheritedEventCount:0,header:{parentSession:'parent'},[Symbol.dispose](){}};const peer={trackStartup:async(root,signal,run)=>run(signal),observeContinuation:async()=>source,assertAdmitting(){},resolveCreationAncestry:async()=>({ancestors:['parent'],path:'child'}),materialize:async()=>assert.fail('unaccepted child must not materialize')};await assert.rejects(SubagentManager.prototype.restoreTarget.call(peer,{},'child',signal),e=>e.code==='NOT_RESUMABLE'&&e.message.includes('initial input was not durably accepted'));
});
