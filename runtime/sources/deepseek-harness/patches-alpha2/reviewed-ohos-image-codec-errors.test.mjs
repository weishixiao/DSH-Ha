// Finite actual JS methods with process.platform test seam; not a real OH/HAP codec.
import test from'node:test';import assert from'node:assert/strict';import{mkdtemp,rm,mkdir,writeFile}from'node:fs/promises';import{join,dirname}from'node:path';
const old=Object.getOwnPropertyDescriptor(process,'platform');Object.defineProperty(process,'platform',{...old,value:'openharmony'});test.after(()=>Object.defineProperty(process,'platform',old));
const m=await import(process.env.CODEC_ATTACHMENT_URL);const{Context}=await import(process.env.CODEC_CORDIS_URL);const target={width:10,height:10,maxImageBytes:1000,imageTargetBytes:500},policy={minShrinkFactor:1.5,byteHeadroom:.9};const ref={attachmentId:'sha256:'+'a'.repeat(64),mediaType:'image/png',bytes:1,width:1,height:1,name:'fixture.png'};
test('actual request validates both byte budgets before codec identity',async()=>{
 await assert.rejects(m.readRequestImageFile('unused',{ref,data:new Uint8Array([1])},{...target,imageTargetBytes:1001},policy,new AbortController().signal),e=>e.code==='INVALID_ATTACHMENT_REF');
 await assert.rejects(m.readRequestImageFile('unused',{ref,data:new Uint8Array([1])},{...target,maxImageBytes:0},policy,new AbortController().signal),e=>e.code==='INVALID_ATTACHMENT_REF');
 assert.throws(()=>m.requestImageVariantId(ref,target,policy),e=>e.code==='OHOS_IMAGE_CODEC_UNAVAILABLE');
});
test('actual request encoder preserves caller cancel before codec or resize',async()=>{
 const reason=Error('cancel-before-encode');await assert.rejects(m.createRequestImage({ref,data:new Uint8Array([1])},target,false,policy,AbortSignal.abort(reason)),e=>e===reason);
});
test('actual public request file preabort wins before cache probe or codec',async()=>{
 const reason=Error('cancel-before-file');await assert.rejects(m.readRequestImageFile('unused',{ref,data:new Uint8Array([1])},target,policy,AbortSignal.abort(reason)),e=>e===reason);
});
test('actual probe/detect/normalize reject absent codec with stable AttachmentError',async()=>{
 for(const call of[()=>m.probeImage(new Uint8Array([1])),()=>m.detectImage(new Uint8Array([1]),{maxPixels:100,maxDimension:10}),()=>m.normalizeImage(new Uint8Array([1]),{width:1,height:1},{maxPixels:100,maxDimension:10,maxBytes:100})])await assert.rejects(call(),e=>e.code==='OHOS_IMAGE_CODEC_UNAVAILABLE');
});
test('actual LocalAttachmentStore missing/corrupt source beats codec identity and leaves no inflight owner',async()=>{
 const root=await mkdtemp(join(process.env.REVIEWED_CODEC_WORK,'codec-source-contract-'));const ctx=new Context();
 try{const store=new m.LocalAttachmentStore(ctx,{dshHome:root});await assert.rejects(store.readImageRequest(ref,target,new AbortController().signal),e=>e.code==='ATTACHMENT_NOT_FOUND');
 const source=m.normalizedImagePath(store.root,ref);await mkdir(dirname(source),{recursive:true});await writeFile(source,'corrupt bytes');
 await assert.rejects(store.readImageRequest(ref,target,new AbortController().signal),e=>e.code==='ATTACHMENT_CORRUPT');
 await Promise.resolve();assert.equal(store.requestInflight.size,0);
 }finally{await ctx.fiber.dispose();await rm(root,{recursive:true,force:true})}
});
