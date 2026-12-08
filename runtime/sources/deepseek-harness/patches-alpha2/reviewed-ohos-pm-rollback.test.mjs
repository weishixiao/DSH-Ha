// Actual boot/PluginManager/reconcile code; HMR lock and package-backend IO are controlled seams.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, writeFile, readFile, rm, mkdtemp } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { registerHooks } from 'node:module';
import fs from 'node:fs';
const prefix=process.env.REVIEWED_PM_PREFIX, work=process.env.REVIEWED_PM_WORK;
assert(prefix&&work);
const bootUrl=pathToFileURL(join(prefix,'node_modules/@deepseek-ai/dsh-app-boot/lib/index.js')).href;
const fsKey=Symbol.for('dsh.reviewed.pm.fs');
const fsState={active:false,paths:new Map(),directories:new Set(),calls:[],modules:''};globalThis[fsKey]=fsState;
const virtualFs=new URL('./.reviewed-pm-fs.mjs',import.meta.url).href;
const hook=registerHooks({resolve(specifier,context,next){
 if(specifier==='node:fs'&&context.parentURL&&decodeURIComponent(context.parentURL).toLowerCase()===decodeURIComponent(bootUrl).toLowerCase())return {url:virtualFs,shortCircuit:true};
 return next(specifier,context);
},load(url,context,next){if(url!==virtualFs)return next(url,context);return {format:'module',shortCircuit:true,source:`
 import real from 'node:fs'; export * from 'node:fs'; export default real;
 const state=globalThis[Symbol.for('dsh.reviewed.pm.fs')];
 export function existsSync(path){if(!state.active)return real.existsSync(path);state.calls.push(['exists',path]);return path===state.modules;}
 export function readdirSync(path,options){if(!state.active)return real.readdirSync(path,options);state.calls.push(['readdir',path]);
 if(path!==state.modules)throw Error('UNEXPECTED_GENERATION_READDIR');return [...state.paths.keys()].map(path=>({name:path.split(/[\\\\/]/).at(-1),isSymbolicLink:()=>true,isDirectory:()=>false}));}
 export function realpathSync(path){if(!state.active)return real.realpathSync(path);state.calls.push(['realpath',path]);
 if(state.paths.has(path)){const value=state.paths.get(path);if(value===null)throw Object.assign(Error('missing'),{code:'ENOENT'});return value;}return path;}
 realpathSync.native=realpathSync;
 export function statSync(path){if(!state.active)return real.statSync(path);state.calls.push(['stat',path]);return {isDirectory:()=>state.directories.has(path)};}
 `};}});
test.after(()=>{hook.deregister();delete globalThis[fsKey];});
const {boot,loadProfile,loadProfileDirectory,reconcileProfilePatches,linkedProfileRoots}=await import(bootUrl);
async function fixture(t){
 const root=await mkdtemp(join(work,'pm-'));const home=join(root,'home'),dir=join(home,'profiles/web');await mkdir(dir,{recursive:true});
 const probe=join(root,'probe.mjs');await writeFile(probe,'export function apply(ctx,config){ctx.provide("rollbackProbe",{value:config.value});}\n');
 const anchor=join(prefix,'node_modules/@deepseek-ai/dsh/package.json'),main=join(dir,'cordis.yml'),patchPath=join(dir,'cordis.patch.yml');
 const rows=[{insert:[{id:'manager',name:pathToFileURL(join(prefix,'node_modules/@deepseek-ai/dsh-plugin-manager/lib/index.js')).href},
 {id:'witness',name:pathToFileURL(probe).href,config:{value:'before'}}]}];
 await writeFile(main,'[]\n');await writeFile(patchPath,JSON.stringify(rows));await writeFile(join(dir,'package.json'),JSON.stringify({name:'review-profile',private:true,dependencies:{},dsh:{profile:{bundles:[]}}}));
 const calls=[];let failFinish=false,ctx;const platform=Object.getOwnPropertyDescriptor(process,'platform');const symbol=Symbol.for('dsh.go.ohos.plugins');const previous=Object.getOwnPropertyDescriptor(globalThis,symbol);
 const backend={accepts:()=>true,recoverProfile(path){calls.push(['recover',path]);},begin(profile){calls.push(['begin',profile.dir]);return {finish(ok){calls.push(['finish',ok]);if(failFinish)throw Error('synthetic transaction publication failure');}}},restore(){calls.push(['restore']);}};
 Object.defineProperty(process,'platform',{...platform,value:'openharmony'});globalThis[symbol]=backend;
 t.after(async()=>{try{await ctx?.fiber.dispose();}finally{Object.defineProperty(process,'platform',platform);if(previous)Object.defineProperty(globalThis,symbol,previous);else delete globalThis[symbol];await rm(root,{recursive:true,force:true});}});
 const loaded=loadProfile('dsh','web',anchor,home);
 ctx=await boot('dsh',main,rows,async c=>{
  c.provide('profileContext',{name:'web',dir,patchPath,installAnchor:anchor,startedBundles:loaded.layers.map(l=>l.packageName),cwd:root,home,overlayPaths:[],telemetryDisabledEnv:'1'});
  c.provide('hmr',{runExclusive:async callback=>{calls.push(['exclusive']);return callback();},reconcileProfile:async()=>({warnings:[],pending:[]})});
 });
 assert(ctx.pluginManager);assert.equal(ctx.get('rollbackProbe').value,'before');
 return {ctx,dir,home,anchor,patchPath,rows,calls,backend,setFailFinish(){failFinish=true;},
 async mutate(){const next=[{insert:[rows[0].insert[0],{...rows[0].insert[1],config:{value:'mutated'}}]}];
 await writeFile(patchPath,JSON.stringify(next));await reconcileProfilePatches(ctx,next,'dsh');assert.equal(ctx.get('rollbackProbe').value,'mutated');}};
}

test('owned OH generations remain roots while ordinary excluded/missing/file targets stay excluded',()=>{
 const platform=Object.getOwnPropertyDescriptor(process,'platform');
 const profiles=join(work,'generation-control','profiles'),dir=join(profiles,'web'),modules=join(dir,'node_modules');
 const outside=join(work,'generation-control','outside-package'),inside=join(dir,'ordinary-package'),generation=join(dir,'.plugin-manager','ohos','generations','g1','pkg'),file=join(work,'generation-control','file');
 fsState.modules=modules;fsState.paths=new Map([[join(modules,'outside'),outside],[join(modules,'inside'),inside],
 [join(modules,'generation'),generation],[join(modules,'file'),file],[join(modules,'missing'),null]]);
 fsState.directories=new Set([outside,inside,generation]);fsState.calls=[];fsState.active=true;
 try{
  Object.defineProperty(process,'platform',{...platform,value:'openharmony'});
  assert.deepEqual(linkedProfileRoots({dir},profiles).map(r=>r.name),['generation','outside']);
  Object.defineProperty(process,'platform',{...platform,value:'linux'});
  assert.deepEqual(linkedProfileRoots({dir},profiles).map(r=>r.name),['outside']);
  assert(fsState.calls.some(r=>r[0]==='realpath'));assert(fsState.calls.some(r=>r[0]==='stat'));
  assert(fsState.calls.every(r=>r[1].startsWith(work)),'all controlled paths stay inside work');
 }finally{fsState.active=false;Object.defineProperty(process,'platform',platform);}
});

test('actual profile entry points recover before reading profile and boot service remains live',{timeout:10000},async t=>{
 const f=await fixture(t);f.calls.length=0;
 // loadProfile has its own recovery hook and delegates to loadProfileDirectory,
 // whose independent entry hook runs again. The direct directory call adds one.
 f.calls.push(['entry','loadProfile']);
 loadProfile('dsh','web',f.anchor,f.home);
 assert.deepEqual(f.calls,[['entry','loadProfile'],['recover',f.dir],['recover',f.dir]]);
 f.calls.push(['entry','loadProfileDirectory']);
 loadProfileDirectory('dsh',f.dir,f.anchor);
 assert.deepEqual(f.calls,[['entry','loadProfile'],['recover',f.dir],['recover',f.dir],
  ['entry','loadProfileDirectory'],['recover',f.dir]]);
 console.log('# REVIEWED_PM_RECOVERY '+JSON.stringify({loadProfile:2,loadProfileDirectory:1,total:3}));
 assert.equal(f.ctx.get('rollbackProbe').value,'before');
});

test('actual install transaction seam commits once without live-state regression',{timeout:10000},async t=>{
 const f=await fixture(t);f.calls.length=0;let ran=false;
 const result=await f.ctx.pluginManager.change(async()=>{ran=true;await writeFile(join(f.dir,'install-marker'),'installed fixture');},
 {stage:'install'},'install',{target:'synthetic',version:'1'});
 assert(ran);assert.equal(await readFile(join(f.dir,'install-marker'),'utf8'),'installed fixture');
 assert.equal(result.application,'applied');assert.equal(f.calls.filter(r=>r[0]==='begin').length,1);
 assert.deepEqual(f.calls.filter(r=>r[0]==='finish'),[['finish',true]]);assert.equal(f.ctx.get('rollbackProbe').value,'before');
});

test('real running service mutation is restored only by the rollback reconcile call',{timeout:10000},async t=>{
 const f=await fixture(t);f.calls.length=0;f.setFailFinish();let mutated=false;
 const result=await f.ctx.pluginManager.change(async()=>{await f.mutate();mutated=true;throw Error('operation failed after real mutation');},
 {stage:'remove'},'remove',{target:'synthetic',version:'1'});
 assert(mutated,'operation actually changed running service');assert.equal(result.application,'failed');
 assert.deepEqual(f.calls.filter(r=>r[0]==='finish'),[['finish',false]]);
 assert.equal(f.ctx.get('rollbackProbe').value,'before','rollback must restore actual running service, not warning evidence');
 assert(!result.error.diagnostic.includes('Live plugin rollback failed'));
});
