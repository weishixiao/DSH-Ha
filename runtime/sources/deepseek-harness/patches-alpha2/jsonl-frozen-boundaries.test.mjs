import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import test from 'node:test';
const load=name=>import(pathToFileURL(join(resolve(process.env.DSH_PREFIX),'node_modules/@deepseek-ai',name,'lib/index.js')));
const [{Context},{SessionStore,appendPluginRecord},jsonl]=await Promise.all(['cordis','dsh-session','dsh-session-persistence-jsonl'].map(load));
for(const compression of ['none','zstd']) {
 test(`${compression}: published event ownership stays detached, frozen and durable`,async t=>{
  const root=await fs.mkdtemp(join(tmpdir(),'frozen-boundary-')),ctx=new Context();
  t.after(async()=>{await ctx.fiber.dispose();await fs.rm(root,{recursive:true,force:true});});
  const store=new SessionStore(ctx);await jsonl.apply(ctx,{root,compression});
  const session=store.prepare('immutable-'+compression,{meta:{delegationDepth:0}}),writer=await ctx.sessionPersistence.create(session.header),detach=store.enter(session);
  const seen=[];ctx.on('session/event',(subject,event)=>{if(subject===session)seen.push(event);});
  try {
   store.announce(session);
   const coreInput={turn:1},pluginInput={nested:{values:['original']}};
   const core=session.append('turn/start',coreInput);
   appendPluginRecord(session,'plugin:fixture/immutable',pluginInput);
   coreInput.turn=99;pluginInput.nested.values[0]='mutated';
   assert.equal(seen[0],core);
   for(const event of seen){assert(Object.isFrozen(event));assert(Object.isFrozen(event.data));assert.throws(()=>{event.seq=999;},TypeError);}
   assert(Object.isFrozen(seen[1].data.nested.values));
   assert.throws(()=>{seen[1].data.nested.values.push('observer');},TypeError);
   await ctx.sessionPersistence.flush();await writer.close();
   const reader=await ctx.sessionPersistence.open(session.id,'read');
   try{const {events}=await reader.read();assert.equal(events[0].data.turn,1);assert.deepEqual(events[1].data.nested.values,['original']);assert.deepEqual(events.map(e=>e.seq),[0,1]);}
   finally{await reader.close();}
  }finally{await writer.close();detach();}
 });
}
