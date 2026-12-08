import test from 'node:test';import assert from 'node:assert/strict';import {registerHooks}from'node:module';import{pathToFileURL}from'node:url';import{join}from'node:path';
const mode=process.env.REVIEWED_COMPOSITION_MODE;assert(['methods','remote-skill','sharp-speech'].includes(mode));
if(mode==='methods'){
let kitResolves=0;const hook=registerHooks({resolve(s,c,next){if(s==='@deepseek-ai/libreoffice-kit'){kitResolves++;throw Object.assign(Error('converter deliberately absent, no native call'),{code:'ERR_MODULE_NOT_FOUND'});}return next(s,c)}});
const prefix=process.env.REVIEWED_COMPOSITION_PREFIX;const{Context}=await import(pathToFileURL(join(prefix,'node_modules/@deepseek-ai/cordis/lib/index.js')).href);const{OfficeKit,OfficeKitError,Config}=await import(pathToFileURL(join(prefix,'node_modules/@deepseek-ai/dsh-office-kit/lib/index.js')).href);const platform=Object.getOwnPropertyDescriptor(process,'platform');Object.defineProperty(process,'platform',{...platform,value:'openharmony'});test.after(()=>{hook.deregister();Object.defineProperty(process,'platform',platform)});
for(const method of['convert','renderImages','convertTo','recalculate'])test('OH public '+method+' refuses before Kit import and slot allocation',async()=>{
 const ctx=new Context();try{const service=new OfficeKit(ctx,Config({outputDirectory:join(process.cwd(),'unused-office')}));let reads=0;const before=kitResolves;
 const request={extension:'docx',source:{key:'fixture-'+method,version:'1',bytes:1,read:async()=>{reads++;return{version:'1',bytes:Buffer.from('x')}}},output:{owner:'fixture',name:'fixture'},format:'pdf',maxImages:1,maxPixels:1000000,maxDimension:1000,maxBytes:1000};
 await assert.rejects(service[method](request,new AbortController().signal),e=>{assert(e instanceof OfficeKitError);assert.equal(e.code,'unavailable');assert.match(e.message,/鸿蒙本机不支持 Office/);return true});
 assert.equal(reads,1,'authorized deferred source read occurs in shared queue');assert.equal(kitResolves,before);assert.equal(service.slots.length,0);assert.equal(service.loadedKit,undefined);
 }finally{await ctx.fiber.dispose()}
});
}
if(mode==='remote-skill'){
const prefix=process.env.REVIEWED_COMPOSITION_PREFIX;const load=async name=>await import(pathToFileURL(join(prefix,'node_modules/@deepseek-ai',name,'lib/index.js')).href);const{Context}=await load('cordis');const{OfficeKit,Config}=await load('dsh-office-kit');const skill=await load('dsh-skill-office');
function platform(t,value){const old=Object.getOwnPropertyDescriptor(process,'platform');Object.defineProperty(process,'platform',{...old,value});t.after(()=>Object.defineProperty(process,'platform',old));}
async function service(t,extra={}){
 const ctx=new Context();t.after(()=>ctx.fiber.dispose());let calls=[];const absolute=join(process.cwd(),'authorized.docx'),scope={sessionId:'synthetic-session',workspaceRoot:process.cwd()};
 ctx.provide('workspaceFiles',{readBytes:async(s,p,o,signal)=>{calls.push('authorize');assert.equal(s,scope);assert.equal(p,'authorized.docx');assert.deepEqual(o.range,{offset:0,length:1});signal.throwIfAborted();return{absolutePath:absolute,version:'v1'};},stat:async()=>{calls.push('workspace-stat');return{absolutePath:absolute,version:'v1',bytes:1};},...extra});
 ctx.provide('fs',{resolve:async p=>{calls.push('fs-resolve');assert.equal(p,absolute);return absolute;},stat:async()=>{calls.push('fs-stat');return{type:'file',version:'v1'};},processPath:p=>p,readBytes:async()=>{calls.push('fs-read');return Buffer.from('x');}});
 const kit=new OfficeKit(ctx,Config({outputDirectory:join(process.cwd(),'unused-office-output')}));return{ctx,kit,scope,calls};
}
test('actual Remote render authorizes source and preserves OH unavailable reason and actionable text',async t=>{
 platform(t,'openharmony');const f=await service(t);await assert.rejects(f.kit.render(f.scope,'authorized.docx','foreground',new AbortController().signal),e=>{
 assert.equal(e.code,'document-render/failed');assert.equal(e.data?.reason??e.details?.reason??e.payload?.reason,'unavailable');assert.match(e.message,/鸿蒙本机不支持 Office/);return true;});
 assert.deepEqual(f.calls,['authorize','workspace-stat','fs-resolve','fs-stat','fs-read','workspace-stat']);assert.equal(f.kit.remoteRequests.size,0);assert.equal(f.kit.slots.length,0);
});
test('actual Remote render cancellation wins before authorization',async t=>{
 platform(t,'openharmony');const f=await service(t);await assert.rejects(f.kit.render(f.scope,'authorized.docx','foreground',AbortSignal.abort(Error('cancel fixture'))),e=>e.code==='gateway/cancelled');assert.deepEqual(f.calls,[]);assert.equal(f.kit.remoteRequests.size,0);
});
test('actual Remote render non-unavailable Office error retains generic message',async t=>{
 platform(t,'openharmony');const f=await service(t);await assert.rejects(f.kit.render(f.scope,'unsupported.txt','foreground',new AbortController().signal),e=>{assert.equal(e.code,'document-render/failed');assert.equal(e.message,'Office conversion failed.');assert.equal(e.data?.reason??e.details?.reason??e.payload?.reason,'unsupported-format');return true});assert.deepEqual(f.calls,[]);
});
test('actual asset provider preserves metadata and adds OH guidance only to loaded content',async t=>{
 const ctx=new Context();t.after(()=>ctx.fiber.dispose());let factory;ctx.provide('skills',{registerProvider:f=>{factory=f;return()=>{}}});skill.apply(ctx,skill.Config({assetRoot:join(prefix,'node_modules/@deepseek-ai/dsh-skill-office/assets')}));
 const provider=factory({invalidate(){assert.fail('valid real assets should load')}});const old=Object.getOwnPropertyDescriptor(process,'platform');t.after(()=>Object.defineProperty(process,'platform',old));
 Object.defineProperty(process,'platform',{...old,value:'linux'});const a=await provider.list({signal:new AbortController().signal});assert.equal(a.complete,true);assert.equal(a.candidates.length,1);const plain=await provider.get(a.candidates[0],{signal:new AbortController().signal});
 Object.defineProperty(process,'platform',{...old,value:'openharmony'});const b=await provider.list({signal:new AbortController().signal});const oh=await provider.get(b.candidates[0],{signal:new AbortController().signal});assert.deepEqual(a,b);assert.deepEqual({...plain,content:undefined},{...oh,content:undefined});assert.match(oh.content,/鸿蒙本机不提供 LibreOffice/);assert.doesNotMatch(plain.content,/鸿蒙本机不提供 LibreOffice/);assert(oh.content.includes(plain.content.split('\n\n## Python environment')[0]));
});
}
if(mode==='sharp-speech'){
const attachment=await import(process.env.REVIEWED_SHARP_URL),speech=await import(process.env.REVIEWED_SPEECH_URL);const prior=Object.getOwnPropertyDescriptor(process,'platform');test.after(()=>Object.defineProperty(process,'platform',prior));
test('actual Sharp boundary on OH rejects before loading codec',()=>{Object.defineProperty(process,'platform',{...prior,value:'openharmony'});assert.throws(()=>attachment.requireSharp(),e=>e.code==='OHOS_IMAGE_CODEC_UNAVAILABLE');assert.equal(globalThis[Symbol.for('reviewed.sharp.loads')],0);});
test('actual Sharp nonOH boundary retains lazy module identity',()=>{Object.defineProperty(process,'platform',{...prior,value:'win32'});const value=attachment.requireSharp();assert.equal(typeof value,'function');assert.equal(value,attachment.requireSharp());assert.equal(globalThis[Symbol.for('reviewed.sharp.loads')],1);});
test('actual speech runtime OH failure is explicit and does not inspect model paths',()=>{Object.defineProperty(process,'platform',{...prior,value:'openharmony'});assert.throws(()=>speech.resolveRuntime({}),e=>e.code==='ERR_OHOS_LOCAL_SPEECH_UNAVAILABLE');});
test('actual speech nonOH runtime resolves real locked asset metadata without worker launch',()=>{Object.defineProperty(process,'platform',{...prior,value:'win32'});const value=speech.resolveRuntime({dataRoot:join(process.cwd(),'private-speech'),precision:'int8'});assert(value.lock.models.int8);assert(value.paths.model.startsWith(process.cwd()));assert(value.paths.worker.endsWith('worker.js'));});
}
