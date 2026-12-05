import test from 'node:test';import assert from 'node:assert/strict';import http from 'node:http';import {once} from 'node:events';import {join} from 'node:path';import {pathToFileURL} from 'node:url';
import {createHttpDispatcher} from '../../../ohos/net/dispatcher.mjs';
const rows=[{file:'openai-responses.js',api:'openai-responses',first:'event: response.created\ndata: {"type":"response.created","response":{"id":"x"}}\n\n'},
{file:'anthropic-messages.js',api:'anthropic-messages',first:'event: message_start\ndata: {"type":"message_start","message":{"id":"x","usage":{"input_tokens":1,"output_tokens":1}}}\n\n'}];
for(const row of rows)for(const mode of ['idle','reset','late-body','abort'])test(row.file+' real loopback '+mode,{timeout:5000},async t=>{
 const timers=new Set();let requests=0;
 const server=http.createServer((req,res)=>{requests++;req.resume();res.writeHead(200,{'content-type':'text/event-stream'});res.flushHeaders();
  if(mode!=='late-body')res.write(row.first);
  if(mode==='reset'){const timer=setTimeout(()=>res.socket.destroy(),20);timers.add(timer);}
 });server.listen(0,'127.0.0.1');await once(server,'listening');
 const dispatcher=createHttpDispatcher({proxyEnv:{},headersTimeout:1000,bodyTimeout:80});
 t.after(async()=>{for(const timer of timers)clearTimeout(timer);await dispatcher.destroy();server.closeAllConnections();await new Promise(r=>server.close(r));});
 const controller=new AbortController();let onResponses=0;
 const fetchImpl=async(input,init)=>{const response=await fetch(input,{...init,dispatcher});onResponses++;if(mode==='abort')controller.abort(new Error('fixture caller cancel'));return response;};
 const {stream}=await import(pathToFileURL(join(process.env.DSH_TEST_PREFIX,'node_modules/@earendil-works/pi-ai/dist/api',row.file)).href);
 const model={id:'fixture',name:'fixture',api:row.api,provider:'fixture',baseUrl:`http://127.0.0.1:${server.address().port}/v1`,reasoning:false,input:['text'],cost:{input:0,output:0,cacheRead:0,cacheWrite:0},contextWindow:1000,maxTokens:100};
 let last;for await(const event of stream(model,{messages:[{role:'user',content:'hi',timestamp:1}]},{apiKey:'synthetic-only',fetch:fetchImpl,maxRetries:0,signal:controller.signal}))last=event;
 console.log('# REVIEWED_PROVIDER_EXCHANGE '+JSON.stringify({sdk:row.file,mode,requests,onResponses}));
 assert.equal(requests,1);assert.equal(onResponses,1,'actual response header callback completed');assert.equal(last.type,'error');
 if(mode==='idle'||mode==='late-body')assert.match(last.error.errorMessage,/HTTP response body timeout/);
 else if(mode==='reset')assert.doesNotMatch(last.error.errorMessage,/HTTP response body timeout/);
 else{assert.equal(last.reason,'aborted');assert.doesNotMatch(last.error.errorMessage,/HTTP response body timeout/);}
});
