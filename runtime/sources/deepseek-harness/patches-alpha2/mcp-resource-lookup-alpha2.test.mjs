import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
assert(process.env.DSH_PREFIX&&process.env.MCP_MODULE);
const original=join(process.env.DSH_PREFIX,'node_modules/@deepseek-ai/dsh-mcp-resources/lib/index.js');
const require=createRequire(original);
const load=name=>import(pathToFileURL(require.resolve(name)).href);
const {Context}=await load('@deepseek-ai/cordis');
const {NamedEntries,bindScopeParent,createScope}=await load('@deepseek-ai/dsh-scope');
const {ToolArgsError}=await load('@deepseek-ai/dsh-tools');
const source=readFileSync(process.env.MCP_MODULE,'utf8').replace(/^import (.+) from "([^"]+)";$/gm,(line,names,name)=>name.startsWith('node:')?line:`import ${names} from ${JSON.stringify(pathToFileURL(require.resolve(name)).href)};`);
const {McpResourceRuntime}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
async function fixture(t){
 const ctx=new Context();const tools=new Map();ctx.provide('tools',{register(tool){const previous=tools.get(tool.name);tools.set(tool.name,tool);return()=>{if(tools.get(tool.name)===tool){if(previous)tools.set(tool.name,previous);else tools.delete(tool.name);}};}});
 await ctx.plugin(McpResourceRuntime).await();t.after(()=>ctx.fiber.dispose());
 let owner;await ctx.inject(['mcpResources'],inner=>{owner=inner;});
 const scopes=[];const scope=()=>{const key={};const owned=createScope(owner,key);scopes.push(owned);return{key,ctx:owned.ctx};};
 t.after(async()=>{for(const owned of scopes.reverse())await owned.rawDispose();});
 const seen=[];const providers=new WeakSet();
 const register=(who,name,label,error)=>{const provider={request(request,exec){seen.push({label,request,exec});if(error)throw error;return{label,...request};}};providers.add(provider);return(who?.ctx??owner).mcpResources.register(name,provider);};
 const request=(name,key,body={method:'resources/list'})=>ctx.mcpResources.request(name,body,{agent:key,signal:new AbortController().signal});
 return{ctx,scope,seen,providers,register,request,tools};
}
for(const count of [0,1,200,2000])test(`actual runtime resolves requested provider without enumerating ${count} unrelated rows`,async t=>{
 const f=await fixture(t);for(let i=0;i<count;i++)f.register(undefined,'server-'+i,'provider-'+i);
 const original=NamedEntries.prototype.entries;let entries=0;const mock=t.mock.method(NamedEntries.prototype,'entries',function*(){for(const row of original.call(this)){if(f.providers.has(row[1]))entries++;yield row;}});
 try{if(count===0)assert.throws(()=>f.request('absent'),error=>error instanceof ToolArgsError);
 else assert.equal(f.request('server-'+(count-1)).label,'provider-'+(count-1));assert.equal(entries,0);}finally{mock.mock.restore();}
});
test('nearest scope wins, sibling stays isolated, and disposal restores ancestor then global',async t=>{
 const f=await fixture(t),parent=f.scope(),child=f.scope(),sibling=f.scope();bindScopeParent(child.key,parent.key);
 f.register(undefined,'shared','global');const removeParent=f.register(parent,'shared','parent');const removeChild=f.register(child,'shared','child');f.register(sibling,'private','private');
 assert.equal(f.request('shared',child.key).label,'child');assert.equal(f.request('shared',parent.key).label,'parent');assert.equal(f.request('shared',sibling.key).label,'global');
 assert.throws(()=>f.request('private',child.key),error=>error instanceof ToolArgsError);await removeChild();assert.equal(f.request('shared',child.key).label,'parent');await removeParent();assert.equal(f.request('shared',child.key).label,'global');
});
test('actual registered tools preserve cursor URI caller signal and provider failure without fallback',async t=>{
 const f=await fixture(t),child=f.scope(),failure=new Error('provider failed');f.register(undefined,'shared','global');const remove=f.register(child,'shared','failing',failure);
 assert.throws(()=>f.request('shared',child.key),error=>error===failure);assert.deepEqual(f.seen.map(x=>x.label),['failing']);await remove();
 const exec={agent:child.key,signal:new AbortController().signal};
 const templates=f.tools.get('list_mcp_resource_templates');const read=f.tools.get('read_mcp_resource');
 assert(templates&&read);assert.deepEqual(await templates.execute({server:'shared',cursor:'cursor'},exec),{label:'global',method:'resources/templates/list',cursor:'cursor'});
 assert.deepEqual(await read.execute({server:'shared',uri:'fixture://document'},exec),{label:'global',method:'resources/read',uri:'fixture://document'});assert.equal(f.seen.at(-1).exec,exec);
});
test('duplicate registration still fails and missing provider retains alpha2 ToolArgsError',async t=>{
 const f=await fixture(t);f.register(undefined,'same','first');assert.throws(()=>f.register(undefined,'same','second'),/already registered/);assert.equal(f.request('same').label,'first');
 assert.throws(()=>f.request('absent'),error=>error instanceof ToolArgsError&&/unavailable in this agent.s scope/.test(error.message));
});
