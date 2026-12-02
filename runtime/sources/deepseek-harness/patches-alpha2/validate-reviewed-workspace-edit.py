#!/usr/bin/env python3
"""Finite workspace mutation consumer gate; sandbox shape-only, not native SAF.

Actual LocalFileSystem eight public cases plus one actual writeFileAtomic body
exposed by an appended private export. Publication builtin peer is bounded to
that module. No runtime file is written; no new OH/sim/product framework exists.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
ORIGINAL='ohos-workspace-edit.diff'
LOCAL='node_modules/@deepseek-ai/dsh-fs-local/lib/index.js'
SANDBOX='node_modules/@deepseek-ai/dsh-fs-sandbox/lib/index.js'
CANDIDATE_SHA='ede99bf0910c23f70b70fe917c907f4ec8dd8017bafea19f8b4152d0879eece3'
BASELINE_SHA='c69208211c3d726890153094303c8a11df8bf4ca2478fd5815b90e53433ee1ee'
TEST=HERE/'reviewed-workspace-edit.test.mjs'
PUBLICATION=HERE/'reviewed-workspace-publication.test.mjs'
METHODS=['writeText','editText','patchText','deleteFile','moveFile']
NAMES=[
 'public writeText consumes workspace whole-write IO and preserves result/version',
 'public editText consumes workspace IO and restores original BOM/CRLF',
 'public patchText consumes workspace IO and restores original BOM/CRLF',
 'public deleteFile consumes workspace IO and returns actual text basis',
 'public moveFile commits destination before source removal and preserves BOM/CRLF/version',
 'actual public write distinguishes committed partial unknown and cleanup errors; stale IO never writes',
 'transaction move excludes UTF8 BOM from near-budget selection and preserves exact BOM/CRLF bytes',
 'caller cancellation before write and scope cleanup uncertainty release locks without misreporting success',
]
PUBLICATION_NAME='actual guarded-create fallback uses0666 and no chmod under OH whole-write default'
BYPASS={'writeText':{NAMES[0],NAMES[5],NAMES[7]},'editText':{NAMES[1]},'patchText':{NAMES[2]},'deleteFile':{NAMES[3],NAMES[7]},'moveFile':{NAMES[4],NAMES[6]}}


def sha(raw):return hashlib.sha256(raw).hexdigest()
def load(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m


def snapshot(node,candidate,baseline):
 paths={Path(__file__).resolve(),node,candidate,TEST,PUBLICATION,HERE/'list-patch-drift.py',HERE/'validate-reviewed-terminal.py',HERE/'validate-reviewed-tools-protocol.py',REPO/'runtime/lib/rtbuild.py',HERE/'port-map.txt',REPO/'runtime/patches/pins.json',REPO/'runtime/patches/series'}
 if baseline is not None:paths.add(baseline)
 paths.update((REPO/'runtime/patches').rglob('*.diff'));paths.update(HERE.rglob('*.diff'))
 files={str(p.resolve()):sha(p.read_bytes()) for p in sorted(paths)}
 return {'files':files,'sha256':sha(json.dumps(files,sort_keys=True).encode())}


def bind(before,after):return {'inputsBefore':before,'inputsAfter':after,'inputsUnchanged':before==after,'changedInputs':[p for p in sorted(before['files'].keys()|after['files'].keys()) if before['files'].get(p)!=after['files'].get(p)]}


def apply(rt,prefix,overlay,path):
 parsed=rt.parse_unified_diff(path.read_text(encoding='utf-8'))
 if len(parsed)!=2 or {r for r,_ in parsed}!={LOCAL,SANDBOX} or any(not h for _,h in parsed):raise ValueError('Workspace patch must contain exactly two complete targets')
 out=dict(overlay)
 for r,h in parsed:
  raw=out.get(r)
  if raw is None:raw=(prefix/r).read_text(encoding='utf-8',errors='surrogateescape')
  out[r]=rt.apply_hunks(raw,h,path.name)
 return out


def unchanged_bodies(baseline,fixed):
 names=METHODS+['writeTarget']
 for index,name in enumerate(METHODS):
  a=baseline.index('\tasync '+name+'(');b=baseline.index('\tasync '+names[index+1]+'(',a)
  method=baseline[a:b];body=method[method.index('{')+1:method.rfind('}')]
  x=fixed.index('\tasync '+name+'(');y=fixed.index('\tasync '+names[index+1]+'(',x)
  if '\t\tif (!withWorkspace) {'+body+'\n\t\t}' not in fixed[x:y]:raise ValueError('Non-scope original body changed: '+name)
 return True


def derived_missing_consumers(fixed):
 """Test-only control from the five verbatim no-scope bodies in fixed.

 This is neither an upstream preimage nor a production patch. Keep all other
 fixed code (including publication fallback) unchanged and disable only the
 five optional transaction consumers. No JS parser/brace counting guesses.
 """
 result=dict(fixed);text=result[LOCAL];names=METHODS+['writeTarget']
 for index,name in enumerate(METHODS):
  start=text.index('\tasync '+name+'(');end=text.index('\tasync '+names[index+1]+'(',start)
  block=text[start:end]
  marker='\n\t\tif (!withWorkspace) {'
  boundary='\n\t\t}\n\n'
  if block.count(marker)!=1 or block.count(boundary)!=1:
   raise ValueError('Missing/ambiguous preserved ordinary branch: '+name)
  signature,tail=block.split(marker,1);body,unused=tail.split(boundary,1)
  if signature.count(', withWorkspace)')!=1 or 'try { return await withWorkspace(apply); }' not in unused:
   raise ValueError('Incomplete consumer boundary: '+name)
  original=signature.replace(', withWorkspace)',')',1)+body+'}\n'
  # body includes the original trailing newline/tab indentation before its
  # closing brace. Preserve exactly, verified by unchanged_bodies below.
  text=text[:start]+original+text[end:]
 result[LOCAL]=text
 unchanged_bodies(result[LOCAL],fixed[LOCAL])
 if result[SANDBOX]!=fixed[SANDBOX]:raise ValueError('Sandbox changed during control derivation')
 return result


def stage(chain,rt,prefix,ports,candidate,baseline=None):
 ov={};rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=ov)
 before=dict(ov)
 for rel in (LOCAL,SANDBOX):
  if rel not in before:before[rel]=(prefix/rel).read_text(encoding='utf-8')
 fixed=apply(rt,prefix,before,candidate)
 missing=apply(rt,prefix,before,baseline) if baseline is not None else derived_missing_consumers(fixed)
 unchanged_bodies(missing[LOCAL],fixed[LOCAL])
 if missing[SANDBOX]!=fixed[SANDBOX]:raise ValueError('Sandbox five-parameter dispatch changed from baseline')
 return before,missing,fixed,rows


def mutation(overlay,kind):
 out=dict(overlay);text=out[LOCAL]
 if kind in METHODS:
  start=text.index('\tasync '+kind+'(');next_name=(METHODS+['writeTarget'])[METHODS.index(kind)+1];end=text.index('\tasync '+next_name+'(',start)
  block=text[start:end];token='try { return await withWorkspace(apply); }'
  if block.count(token)!=1:raise ValueError('Method bypass must uniquely match: '+kind)
  text=text[:start]+block.replace(token,'try { return await apply(); }',1)+text[end:]
 elif kind=='bom':
  token='Buffer.byteLength(content, "utf8") - (original.bom ? 3 : 0) < this.config.diffBasisMaxBytes ? await readTextForDiff(destination.targetKey, this.config.diffBasisMaxBytes, signal, io?.destination.openDiffInput)'
  if text.count(token)!=1:raise ValueError('BOM negative must uniquely match')
  text=text.replace(token,token.replace(' - (original.bom ? 3 : 0)',''),1)
 elif kind=='permission':
  token='(internals.openPublicationFile ?? open)(absolutePath, "wx", directoryDefault ? 0o666 : 384)'
  if text.count(token)!=1:raise ValueError('Permission negative must uniquely match')
  text=text.replace(token,'(internals.openPublicationFile ?? open)(absolutePath, "wx", 384)',1)
 else:raise ValueError('Unknown mutation')
 out[LOCAL]=text;return out


PUBLICATION_PEER="""const log=globalThis.__publicationLog;
export const access=async()=>{}, opendir=async()=>{},statfs=async()=>{},realpath=async p=>p,stat=async()=>({}),readdir=async()=>[],readFile=async()=>Buffer.from(''),unlink=async()=>{},rmdir=async()=>{},truncate=async()=>{},copyFile=async()=>{};
export const lstat=async()=>({mode:0o700,gid:1,isFile:()=>false});
export const mkdir=async()=>{},chmod=async()=>{},rm=async()=>{},rename=async()=>{},link=async()=>{};
export const open=async()=>({chmod:async()=>{},writeFile:async()=>{},sync:async()=>{},close:async()=>{}});
"""


def script_for(prefix,overlay,publication=False):
 out=dict(overlay)
 if publication:out[LOCAL]+='\nexport { writeFileAtomic as reviewedWriteFileAtomic };\n'
 modules={unquote((prefix/r).as_uri()).casefold():{'source':s,'format':'commonjs' if r.endswith('.cjs') else 'module'} for r,s in out.items() if r.endswith(('.js','.mjs','.cjs'))}
 target=unquote((prefix/LOCAL).as_uri()).casefold()
 setup=("const log=[];globalThis.__publicationLog=log;globalThis.__publicationHandle={chmod:async m=>log.push(['publication-chmod',m]),writeFile:async()=>log.push(['publication-write']),sync:async()=>log.push(['publication-sync']),close:async()=>log.push(['publication-close'])};\n" if publication else '')
 return ("import{registerHooks}from'node:module';const modules="+json.dumps(modules,ensure_ascii=True)+';const target='+json.dumps(target)+';const counts={};const fake="file:///reviewed-publication-peer.mjs";const peer='+json.dumps(PUBLICATION_PEER)+';\n'+setup
  +"registerHooks({resolve(s,c,n){if("+str(publication).lower()+"&&s==='node:fs/promises'&&decodeURIComponent(c.parentURL||'').toLowerCase()===target)return{url:fake,shortCircuit:true};return n(s,c);},load(u,c,n){if(u===fake)return{source:peer,format:'module',shortCircuit:true};const key=decodeURIComponent(u).toLowerCase();if(Object.hasOwn(modules,key)){counts[key]=(counts[key]||0)+1;return{...modules[key],shortCircuit:true};}return n(u,c);}});\n"
  +"process.on('exit',()=>console.log('# WORKSPACE_TARGET_HOOK '+JSON.stringify(counts)));\n"
  +'await import('+json.dumps((PUBLICATION if publication else TEST).as_uri())+');\n')


def failures_for(label):
 if label=='baseline':return set(NAMES)
 if label=='fixed' or label=='publication-fixed':return set()
 if label=='bom':return {NAMES[6]}
 if label=='publication-negative':return {PUBLICATION_NAME}
 return BYPASS[label]


def parse_failures(output):
 rows={}
 for match in re.finditer(r'^not ok \d+ - ([^\n]+)\n(.*?)(?=^# Subtest:|^1\.\.\d+|\Z)',output,re.M|re.S):
  name,block=match.groups();codes=re.findall(r"^  code: '([^']+)'",block,re.M)
  if name in rows or not codes:raise ValueError('Missing/duplicate failure identity: '+name)
  # Node includes the caught assertion actual error at the same indent. The
  # first code is the test failure; retain the whole block for diagnostics.
  rows[name]={'code':codes[0],'diagnostic':block}
 return rows


def diagnostic_ok(label,name,row):
 text=row.get('diagnostic','');code=row.get('code')
 if code not in {'ERR_ASSERTION','FS_STALE_VERSION','FS_NOT_FOUND'} or any(x in text for x in ('ReferenceError','Cannot find module','ERR_MODULE_NOT_FOUND')):return False
 if label=='bom':return code=='ERR_ASSERTION' and "'old\\n'" in text and ('null' in text or 'actual: ~' in text)
 if label=='publication-negative':return code=='ERR_ASSERTION' and '438' in text and '384' in text
 return True


def accepted(run,label):
 names=failures_for(label);total=1 if label.startswith('publication-') else 8
 actual=run.get('failures',{})
 # Missing-consumer/bypass probes deliberately use nonexistent virtual keys, so
 # only exact named FS_STALE/NOT_FOUND or assertions are accepted, never load errors.
 return (not run.get('error') and run.get('exitCode')==(1 if names else 0) and run.get('targetHookHits')==1
  and run.get('counts')=={'tests':total,'pass':total-len(names),'fail':len(names),'skipped':0,'cancelled':0,'todo':0}
  and set(actual)==names and all(diagnostic_ok(label,name,row) for name,row in actual.items()))


def execute(common,protocol,node,prefix,work,overlay,label,timeout):
 temp=(work/label).resolve()
 if temp.is_relative_to(prefix):raise ValueError('Work resolves into prefix')
 temp.mkdir(parents=True,exist_ok=True)
 args=[str(node),'--test-reporter=tap','--input-type=module','-']
 try:
  p=subprocess.run(args,input=script_for(prefix,overlay,label.startswith('publication-')),capture_output=True,encoding='utf-8',errors='replace',cwd=temp,env=common.clean_environment(prefix,temp),timeout=timeout)
  run={'argv':args,'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  try:
   run['counts']=common.tap_counts(p.stdout);run['failures']=parse_failures(p.stdout)
   records=re.findall(r'^# WORKSPACE_TARGET_HOOK (.+)$',p.stdout,re.M)
   if len(records)!=1:raise ValueError('Missing/duplicate target hook')
   hits=json.loads(records[0]);run['moduleHookCounts']=hits;run['targetHookHits']=hits.get(unquote((prefix/LOCAL).as_uri()).casefold(),0)
  except (ValueError,KeyError) as error:run['error']=str(error)
 except subprocess.TimeoutExpired:run={'exitCode':None,'error':'outer timeout not negative evidence'}
 run['overlaySha256']={r:sha(s.encode('utf-8',errors='surrogateescape')) for r,s in sorted(overlay.items())};run['passed']=accepted(run,label);return run


def validate(common,protocol,node,prefix,work,candidate,baseline,timeout):
 if sha(candidate.read_bytes())!=CANDIDATE_SHA or (baseline is not None and sha(baseline.read_bytes())!=BASELINE_SHA):raise ValueError('Frozen explicit candidate/baseline changed')
 chain=load(HERE/'list-patch-drift.py','workspace_chain');rt=chain.load_rtbuild(REPO);ports=chain.load_ports(HERE/'port-map.txt',REPO)
 _,missing,fixed,rows=stage(chain,rt,prefix,ports,candidate,baseline)
 arms={'baseline':missing,'fixed':fixed,**{name:mutation(fixed,name) for name in METHODS},'bom':mutation(fixed,'bom'),'publication-fixed':fixed,'publication-negative':mutation(fixed,'permission')}
 syntax={}
 for label,ov in arms.items():
  p=subprocess.run([str(node),'--check','--input-type=module','-'],input=ov[LOCAL],capture_output=True,encoding='utf-8',errors='replace',env=common.clean_environment(prefix,work),timeout=timeout)
  syntax[label]={'exitCode':p.returncode,'stderr':p.stderr}
 results={label:execute(common,protocol,node,prefix,work,ov,label,timeout) for label,ov in arms.items()}
 return {'candidateSha256':CANDIDATE_SHA,'baselineSha256':BASELINE_SHA if baseline is not None else None,'baselineMode':'explicit-c692' if baseline is not None else 'derived-fixed-ordinary-bodies','baselineRole':'Incomplete-consumer test control only, NOT pristine upstream regression evidence','predecessors':rows,'nonScopeFiveBodiesVerbatim':True,
 'sandbox':{'scope':'shape-only, not activated or runtime-tested','sameAsBaseline':True,'fiveDispatchParametersRetained':True,'sourceSha256':sha(fixed[SANDBOX].encode())},
 'syntax':syntax,'runs':results,'passed':all(v['exitCode']==0 for v in syntax.values()) and all(v['passed'] for v in results.values())}


def final_pass(doc):return not doc.get('error') and doc.get('prefixUnchanged') is True and doc.get('inputsUnchanged') is True and doc.get('validation',{}).get('passed',False)


def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ('prefix','node','candidate','report','work-dir'):parser.add_argument('--'+name,type=absolute,required=True)
 parser.add_argument('--baseline',type=absolute,help='Optional reviewed c692 cross-check; CI derives control from fixed when omitted')
 parser.add_argument('--timeout',type=float,default=45);a=parser.parse_args(argv)
 prefix,node,candidate=(p.resolve(strict=True) for p in (a.prefix,a.node,a.candidate));baseline=a.baseline.resolve(strict=True) if a.baseline is not None else None;work,report=a.work_dir.resolve(),a.report.resolve()
 if a.timeout<=0 or work.exists() or work.is_relative_to(prefix) or prefix.is_relative_to(work) or report.is_relative_to(prefix):parser.error('Fresh external disjoint work/report required')
 before_inputs=snapshot(node,candidate,baseline);common=load(HERE/'validate-reviewed-terminal.py','workspace_common');protocol=load(HERE/'validate-reviewed-tools-protocol.py','workspace_protocol');before_hash,before=common.fingerprint(prefix)
 doc={'schema':1,'scope':'Finite five actual LocalFileSystem consumers with transaction IO peers and actual low-level publication body with bounded builtin IO; sandbox shape-only, no native SAF/directory inheritance/device claim','prefix':str(prefix),'node':str(node),'prefixBeforeSha256':before_hash,'passed':False}
 try:
  version=subprocess.run([str(node),'--version'],capture_output=True,encoding='utf-8',env=common.clean_environment(prefix,work),timeout=10);doc['actualNodeVersion']=version.stdout.strip()
  if version.returncode or doc['actualNodeVersion']!='v24.22.3':raise ValueError('Exact official Node24.22.3 required')
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha.2')
  work.mkdir(parents=True);doc['validation']=validate(common,protocol,node,prefix,work,candidate,baseline,a.timeout)
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  after_hash,after=common.fingerprint(prefix);doc['prefixAfterSha256']=after_hash;doc['prefixUnchanged']=before==after;doc['changedPaths']=[p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  try:doc.update(bind(before_inputs,snapshot(node,candidate,baseline)))
  except Exception as error:doc.update(inputsBefore=before_inputs,inputsUnchanged=False,inputError=str(error))
 doc['passed']=final_pass(doc);report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'prefixUnchanged':doc['prefixUnchanged'],'inputsUnchanged':doc.get('inputsUnchanged',False),'report':str(report)}));return 0 if doc['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
