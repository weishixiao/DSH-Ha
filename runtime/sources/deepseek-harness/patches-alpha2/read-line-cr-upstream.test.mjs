// Exact alpha.2 read-render functions; provider chunks are explicit, not a Host run.
import test from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs';import vm from 'node:vm';import {createRequire} from 'node:module';import {join} from 'node:path';
const prefix=process.env.DSH_PREFIX;assert(prefix);const req=createRequire(join(prefix,'package.json'));
const {parse}=req('acorn');const {simple}=req('acorn-walk');
const filename=join(prefix,'node_modules/@deepseek-ai/dsh-tool-fs/lib/index.js');const source=fs.readFileSync(filename,'utf8');
const wanted=['newAccumulator','truncateLine','lineByteSize','wantsNextLine','consumeLine','stripCarriageReturn','finish','buildWindow','formatReadOutput'];const functions=[];
simple(parse(source,{ecmaVersion:'latest',sourceType:'module'}),{FunctionDeclaration(n){if(wanted.includes(n.id.name))functions.push(source.slice(n.start,n.end));}});assert.equal(functions.length,wanted.length);
class FsError extends Error{constructor(message,code){super(message);this.code=code;}}
const api=vm.runInNewContext(functions.join('\n')+'\n({buildWindow,formatReadOutput})',{Buffer,FsError});
const marker='... (line truncated to 2000 chars)';
for(const mode of ['whole','stream']){
 const chunks=text=>mode==='whole'?[text]:(async function*(){for(let n=0;n<text.length;n+=113)yield text.slice(n,n+113);})();
 const cases=[['internal CR with tail','a'.repeat(2000)+'\rtail','a'.repeat(2000)+marker],['internal CR one trailing unit','a'.repeat(2000)+'\rx','a'.repeat(2000)+marker],['capped buffer ends CR','a'.repeat(2001)+'\rtail','a'.repeat(2000)+marker],['actual CRLF exact','a'.repeat(2000)+'\r\n','a'.repeat(2000)],['actual EOF CR exact','a'.repeat(2000)+'\r','a'.repeat(2000)],['exact EOF','a'.repeat(2000),'a'.repeat(2000)],['internal CR inside retained prefix','a'.repeat(1999)+'\rxtail','a'.repeat(1999)+'\r'+marker]];
 for(const [label,input,expected] of cases)test(mode+': '+label,async()=>{const result=await api.buildWindow(chunks(input),{offset:1,limit:2000,maxLineLength:2000,maxBytes:50*1024},filename);assert.equal(result.lines.length,1);assert.equal(result.lines[0].text,expected);assert.equal(result.totalLines,1);});
 test(mode+': offset and exact byte cap',async()=>{const expected='a'.repeat(2000)+marker;const result=await api.buildWindow(chunks('skip\r\n'+'a'.repeat(2000)+'\rtail\r\nnext'),{offset:2,limit:2000,maxLineLength:2000,maxBytes:Buffer.byteLength(expected)},filename);assert.equal(result.lines[0].number,2);assert.equal(result.lines[0].text,expected);assert.equal(result.totalLines,3);assert.match(api.formatReadOutput(filename,{...result,offset:2}),/Use offset=3 to continue/);});
 test(mode+': too-small byte cap',async()=>{const result=await api.buildWindow(chunks('a'.repeat(2000)+'\rtail'),{offset:1,limit:2000,maxLineLength:2000,maxBytes:Buffer.byteLength('a'.repeat(2000)+marker)-1},filename);assert.equal(result.lines.length,0);assert.equal(result.totalLines,1);assert.equal(result.truncatedByBytes,true);});
}
