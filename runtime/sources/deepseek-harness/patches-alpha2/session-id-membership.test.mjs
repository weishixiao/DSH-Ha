import assert from 'node:assert/strict';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import test from 'node:test';
const {filterSessionResults,materializeSessionResultFilters}=await import(pathToFileURL(join(resolve(process.env.DSH_PREFIX),'node_modules/@deepseek-ai/dsh-session-query/lib/index.js')));
const records=['b','a','c'].map(id=>({header:{id,cwd:'/work'},live:true,persisted:false}));
test('empty, singleton and duplicate id filters preserve record order and identity',()=>{
 assert.deepEqual(filterSessionResults(records,[{kind:'id',values:[]}]),[]);
 assert.deepEqual(filterSessionResults(records,[{kind:'id',values:['a']}]),[records[1]]);
 const values=Object.freeze(['c','b','b']);
 const result=filterSessionResults(records,[{kind:'id',values}]);
 assert.deepEqual(result,[records[0],records[2]]);assert.equal(result[0],records[0]);assert.deepEqual(values,['c','b','b']);
});
test('materialized filter owns caller array across mutation and repeated evaluations',()=>{
 const values=['a','b'],input=[{kind:'id',values}],owned=materializeSessionResultFilters(input);
 values.splice(0,2,'c');input[0]={kind:'id',values:[]};
 assert.deepEqual(filterSessionResults(records,owned),[records[0],records[1]]);
 owned[0].values.splice(0,2,'c','c');
 assert.deepEqual(filterSessionResults(records,owned),[records[2]],'a later call compiles a fresh predicate');
});
test('ANDed filters and empty records retain existing behavior',()=>{
 assert.deepEqual(filterSessionResults(records,[{kind:'id',values:['a','b']},{kind:'cwd',values:['/missing']}]),[]);
 assert.deepEqual(filterSessionResults([],[{kind:'id',values:['a','b']}]),[]);
 assert.deepEqual(filterSessionResults(records,[]),records);
});
test('large id clause uses one Set and one has per record without array includes',t=>{
 const values=Array.from({length:10000},(_,i)=>'id-'+i),rows=Array.from({length:2000},(_,i)=>({header:{id:'id-'+(i*7)}}));
 const includes=values.includes;let includesCalls=0,hasCalls=0,constructions=0;
 Object.defineProperty(values,'includes',{value:function(...args){includesCalls++;return includes.apply(this,args);}});
 const NativeSet=globalThis.Set;
 class ObservedSet extends NativeSet{constructor(iterable){super(iterable);if(iterable===values)constructions++;}has(value){hasCalls++;return super.has(value);}}
 globalThis.Set=ObservedSet;t.after(()=>{globalThis.Set=NativeSet;});
 const result=filterSessionResults(rows,[{kind:'id',values}]);
 assert.equal(result.length,1429);assert.equal(includesCalls,0);assert.equal(constructions,1);assert.equal(hasCalls,rows.length);
});
