// Actual candidate prototype/helpers with bounded persistence peers only.
// Not a full Manager, POSIX cold-resume or native persistence proof.
import test from 'node:test';import assert from 'node:assert/strict';
const {ownedMessageAccepted,recoverableOwnedInput,initialMessageFromParent,recoverOwnedInput,SubagentManager}=await import(process.env.TEAM_URL);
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
