import test from'node:test';import assert from'node:assert/strict';import{registerHooks}from'node:module';import{pathToFileURL}from'node:url';import{join}from'node:path';
const prefix=process.env.OFFICE_PREFIX;assert(prefix);let resolves=0,loads=0,sourceReads=0,creates=0;const mode=process.env.OFFICE_PROBE_MODE??'precancel';const virtual=new URL('./locked-kit-boundary.mjs',import.meta.url).href;let failedOnce=false;
const hook=registerHooks({resolve(s,c,next){if(s===virtual)return{url:virtual,shortCircuit:true};if(s==='@deepseek-ai/libreoffice-kit'){resolves++;if(mode==='retry'&&!failedOnce){failedOnce=true;throw Object.assign(Error('explicit missing module boundary'),{code:'ERR_MODULE_NOT_FOUND'});}if(mode!=='precancel')return{url:virtual,shortCircuit:true};}return next(s,c)},load(u,c,next){if(u===virtual){loads++;return{format:'module',shortCircuit:true,source:'export function createConverter(){globalThis[Symbol.for("office.factory.calls")]++;throw new Error("fixture never executes converter");}'}}if(u.includes('/@deepseek-ai/libreoffice-kit/'))loads++;return next(u,c)}});
globalThis[Symbol.for('office.factory.calls')]=0;const {Context}=await import(pathToFileURL(join(prefix,'node_modules/@deepseek-ai/cordis/lib/index.js')).href);const {OfficeKit,Config,OfficeKitError}=await import(pathToFileURL(join(prefix,'node_modules/@deepseek-ai/dsh-office-kit/lib/index.js')).href);
const ctx=new Context();const service=new OfficeKit(ctx,Config({outputDirectory:join(process.env.REVIEWED_OFFICE_WORK,'unused-output')}));
test.after(async()=>{try{await ctx.fiber.dispose();}finally{console.log('# REVIEWED_OFFICE_MEASURE '+JSON.stringify({mode,resolves,loads,sourceReads,slots:service.slots.length,factoryCalls:globalThis[Symbol.for('office.factory.calls')]}));hook.deregister();delete globalThis[Symbol.for('office.factory.calls')];}});
if(mode==='precancel'){
 for(const method of['convert','renderImages','convertTo','recalculate'])test('actual '+method+' precancel retains reason and performs no Kit/source IO',async()=>{
  const reason=Error('synthetic pre-cancel');const source={key:'fixture',version:'1',bytes:1,read:async()=>{sourceReads++;throw Error('must not read')}};
  await assert.rejects(service[method]({extension:'docx',source,output:{owner:'fixture',name:'x'},format:'pdf'},AbortSignal.abort(reason)),e=>e===reason);
  assert.equal(resolves,0);assert.equal(loads,0);assert.equal(sourceReads,0);assert.equal(service.loadedKit,undefined);assert.equal(service.slots.length,0);
 });
}else test('actual loadKit '+mode+' uses one successful promise and retries rejection',async()=>{
 if(mode==='retry'){await assert.rejects(service.loadKit(),e=>e instanceof OfficeKitError&&e.code==='unavailable');await Promise.resolve();assert.equal(service.loadedKit,undefined);}
 const a=service.loadKit(),b=service.loadKit();assert.equal(a,b);const [x,y]=await Promise.all([a,b]);assert.equal(x,y);assert.equal(typeof x.createConverter,'function');assert.equal(service.loadKit(),a);assert.equal(loads,1);assert.equal(resolves,mode==='retry'?2:1);assert.equal(globalThis[Symbol.for('office.factory.calls')],0);
});
