#!/usr/bin/env python3
"""Finite public lookup observer seven-case gate on explicit companion sources.

Real Context and real search/fetch providers; loopback happy requests. Synthetic
ordered auth and dedicated fetch-error peers, no real accounts/native/device.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
TARGET='node_modules/@deepseek-ai/dsh-web-deepseek-api/lib/index.js'
ORIGINAL='companion-public-lookup-observer.diff'
BASENAME='companion-public-lookup-observer-alpha2.diff'
CANDIDATE_SHA='b16198b83d30d7dbef2864f909eb48a81160ee1b0eee9a80e0ab7c14bffb2175'
TEST=HERE/'reviewed-public-lookup.test.mjs'
EXPLICIT={
 'recall':('zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-companion-recall-gates.diff','29bdb1e3aba0728b4e2591f58b4173422f11ebd4d3b84a99bcd4ef265a001f9a'),
 'signals':('zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-companion-signals.diff','0bf1e7301bb65b9f4894ce9f4d7fb203fb367f4a4d939cdcfedf91030feb604d'),
 'phone':('companion-phone-memory-request.diff','53401fc4eb7cb652859e70800390176679dae019686aa5af4664f20446e38e2e'),
 'aux':('companion-auxiliary-single-request.diff','cea4497a8885640842467e0701948eabf1723285d9d8159f725d37c590c47521'),
 'chat':('companion-chat-usage-receipts.diff','fd1cb8f96b19acdc37bffdf6e806d265f2fe502ab478df46e9ea5e24689e67ae'),
}
NAMES=[
 'public search sends one real POST and emits dispatch/http/cloned result in order',
 'public fetch sends one real POST and emits dispatch/http/cloned result in order',
 'settings changed during awaited auth fail before fetch and do not spend one POST',
 'invalid controls/URL/query and thenable guard never dispatch; one-shot is spent before guard throw',
 'ordinary no-observer public provider retains typed decode error and single request',
 'dispatch observer fires on synchronous fetch throw; HTTP error has no provider-result',
 'capability and prepared handle become stale after live plugin disposal; caller cancel dominates auth',
]


def sha(raw):return hashlib.sha256(raw).hexdigest()
def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def sources(chain,rt,ports,explicit):
 natural,_=rt.select_dsh_patches(json.loads((REPO/'runtime/patches/pins.json').read_text(encoding='utf-8')),str(REPO/'runtime/patches'),'ohos')
 selected=[o for o,_ in EXPLICIT.values()]
 if [n for n in natural if n in selected]!=selected or natural.index(selected[-1])>=natural.index(ORIGINAL):raise ValueError('Explicit prerequisite natural order differs')
 result=dict(ports)
 for key,(original,digest) in EXPLICIT.items():
  path=explicit[key].resolve(strict=True)
  if sha(path.read_bytes())!=digest:raise ValueError('Explicit frozen source changed: '+key)
  result[original]=path
 return result


def stage(chain,rt,prefix,ports):
 baseline={};rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=baseline)
 parsed=rt.parse_unified_diff((HERE/BASENAME).read_text(encoding='utf-8'))
 if len(parsed)!=1 or parsed[0][0]!=TARGET or not parsed[0][1]:raise ValueError('Expected one complete web-deepseek-api target')
 if TARGET not in baseline:baseline[TARGET]=(prefix/TARGET).read_text(encoding='utf-8')
 fixed=dict(baseline);fixed[TARGET]=rt.apply_hunks(baseline[TARGET],parsed[0][1],BASENAME)
 token='options.companionObserver?.guard();'
 if fixed[TARGET].count(token)!=1:raise ValueError('Post-auth negative must match exactly once')
 negative=dict(fixed);negative[TARGET]=negative[TARGET].replace(token,'',1)
 return {'baseline':baseline,'fixed':fixed,'negative':negative},rows


def input_snapshot(node,explicit):
 paths={Path(__file__).resolve(),TEST,node,HERE/BASENAME,HERE/'list-patch-drift.py',HERE/'validate-reviewed-terminal.py',HERE/'validate-reviewed-tools-protocol.py',REPO/'runtime/lib/rtbuild.py',HERE/'port-map.txt',REPO/'runtime/patches/pins.json',REPO/'runtime/patches/series',REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json'}
 paths.update(explicit.values());paths.update((REPO/'runtime/patches').rglob('*.diff'));paths.update(HERE.rglob('*.diff'))
 files={str(p.resolve()):sha(p.read_bytes()) for p in sorted(paths)}
 return {'files':files,'sha256':sha(json.dumps(files,sort_keys=True).encode())}


def bind_inputs(before,after):return {'inputsBefore':before,'inputsAfter':after,'inputsUnchanged':before==after,'changedInputs':[p for p in sorted(before['files'].keys()|after['files'].keys()) if before['files'].get(p)!=after['files'].get(p)]}


def script_for(prefix,overlay):
 modules={unquote((prefix/r).as_uri()).casefold():{'source':s,'format':'commonjs' if r.endswith('.cjs') else 'module'} for r,s in overlay.items() if r.endswith(('.js','.mjs','.cjs'))}
 url=unquote((prefix/TARGET).as_uri()).casefold()
 return ("import {registerHooks} from 'node:module';const modules="+json.dumps(modules,ensure_ascii=True)+';const counts={};\n'
 +"registerHooks({load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();if(Object.hasOwn(modules,key)){counts[key]=(counts[key]||0)+1;return {...modules[key],shortCircuit:true};}return next(url,ctx);}});\n"
 +"process.on('exit',()=>console.log('# REVIEWED_LOOKUP_HOOK '+JSON.stringify(counts)));\n"
 +'await import('+json.dumps(TEST.as_uri())+');\n')


def failure_ok(name,row,arm):
 code,text=row.get('code'),row.get('diagnostic','')
 if arm=='negative':return name==NAMES[2] and code=='ERR_ASSERTION' and 'Missing expected rejection.' in text and "operator: 'rejects'" in text
 if name in NAMES[:3]:return code=='ERR_ASSERTION' and "expected: 'function'" in text and "actual: 'undefined'" in text
 if name==NAMES[3]:return code=='ERR_ASSERTION' and 'f.web.prepareCompanionLookupCall is not a function' in text and "operator: 'throws'" in text
 if name==NAMES[5]:return code=='ERR_TEST_FAILURE' and "error: 'f.web.prepareCompanionLookupCall is not a function'" in text
 if name==NAMES[6]:return code=='ERR_TEST_FAILURE' and "error: 'f.web.companionLookupCapability is not a function'" in text
 return False


def accepted(run,arm):
 names=set() if arm=='fixed' else {NAMES[2]} if arm=='negative' else set(NAMES)-{NAMES[4]}
 return (not run.get('error') and run.get('exitCode')==(0 if arm=='fixed' else 1)
  and run.get('counts')=={'tests':7,'pass':7-len(names),'fail':len(names),'skipped':0,'cancelled':0,'todo':0}
  and run.get('targetHookHits')==1 and set(run.get('failures',{}))==names
  and all(failure_ok(n,row,arm) for n,row in run.get('failures',{}).items()))


def execute(common,protocol,node,prefix,work,overlay,arm,timeout):
 temp=(work/arm).resolve()
 if temp.is_relative_to(prefix):raise ValueError('Work inside prefix')
 temp.mkdir(parents=True,exist_ok=True)
 env=common.clean_environment(prefix,temp);env['PATH']=str(node.parent)+(';' + env.get('SYSTEMROOT',env.get('SystemRoot','C:/Windows'))+'/System32' if sys.platform=='win32' else ':/usr/bin:/bin')
 argv=[str(node),'--test-reporter=tap','--input-type=module','-']
 try:
  p=subprocess.run(argv,input=script_for(prefix,overlay),cwd=temp,env=env,capture_output=True,encoding='utf-8',errors='replace',timeout=timeout)
  run={'argv':argv,'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  try:
   run['counts']=common.tap_counts(p.stdout);run['failures']=protocol.failures(p.stdout)
   records=re.findall(r'^# REVIEWED_LOOKUP_HOOK (.+)$',p.stdout,re.M)
   if len(records)!=1:raise ValueError('Missing/duplicate hook')
   hits=json.loads(records[0]);run['moduleHookCounts']=hits;run['targetHookHits']=hits.get(unquote((prefix/TARGET).as_uri()).casefold(),0)
  except (ValueError,KeyError) as error:run['error']=str(error)
 except subprocess.TimeoutExpired:run={'exitCode':None,'error':'outer timeout not negative evidence'}
 run['overlaySha256']={r:sha(s.encode('utf-8',errors='surrogateescape')) for r,s in sorted(overlay.items())};run['passed']=accepted(run,arm);return run


def validate(common,protocol,node,prefix,work,explicit,timeout):
 if sha((HERE/BASENAME).read_bytes())!=CANDIDATE_SHA:raise ValueError('Frozen observer candidate changed')
 chain=load(HERE/'list-patch-drift.py','lookup_chain');rt=chain.load_rtbuild(REPO)
 ports=sources(chain,rt,chain.load_ports(HERE/'port-map.txt',REPO),explicit)
 arms,rows=stage(chain,rt,prefix,ports)
 syntax={}
 for arm,overlay in arms.items():
  p=subprocess.run([str(node),'--check','--input-type=module','-'],input=overlay[TARGET],capture_output=True,encoding='utf-8',errors='replace',env=common.clean_environment(prefix,work),timeout=timeout)
  syntax[arm]={'exitCode':p.returncode,'stderr':p.stderr}
 runs={arm:execute(common,protocol,node,prefix,work,ov,arm,timeout) for arm,ov in arms.items()}
 return {'candidateSha256':CANDIDATE_SHA,'explicitSources':{k:{'path':str(explicit[k]),'sha256':d,'original':o} for k,(o,d) in EXPLICIT.items()},'predecessors':rows,'syntax':syntax,'arms':runs,'passed':all(v['exitCode']==0 for v in syntax.values()) and all(r['passed'] for r in runs.values())}


def final_pass(doc):return not doc.get('error') and doc.get('prefixUnchanged') is True and doc.get('inputsUnchanged') is True and doc.get('validation',{}).get('passed',False)


def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 for key in ('prefix','node','report','work-dir',*EXPLICIT):parser.add_argument('--'+key,type=absolute,required=True)
 parser.add_argument('--timeout',type=float,default=45);a=parser.parse_args(argv)
 prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);work,report=a.work_dir.resolve(),a.report.resolve();explicit={k:getattr(a,k).resolve(strict=True) for k in EXPLICIT}
 if a.timeout<=0 or work.exists() or work.is_relative_to(prefix) or prefix.is_relative_to(work) or report.is_relative_to(prefix):parser.error('Fresh external disjoint work and report required')
 before_inputs=input_snapshot(node,explicit);common=load(HERE/'validate-reviewed-terminal.py','lookup_common');protocol=load(HERE/'validate-reviewed-tools-protocol.py','lookup_protocol');before_hash,before=common.fingerprint(prefix)
 doc={'schema':1,'scope':'Only seven finite public lookup API cases on five explicit companion delta prerequisites; not independent recall/phone/aux/chat, rate-timing, credential-revocation, native/device acceptance','prefix':str(prefix),'node':str(node),'nodeSha256':sha(node.read_bytes()),'prefixBeforeSha256':before_hash,'passed':False}
 try:
  version=subprocess.run([str(node),'--version'],capture_output=True,encoding='utf-8',env=common.clean_environment(prefix,work),timeout=10)
  doc['actualNodeVersion']=version.stdout.strip()
  if version.returncode or doc['actualNodeVersion']!='v24.22.3':raise ValueError('Exact official Node24.22.3 required')
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha.2')
  work.mkdir(parents=True);doc['validation']=validate(common,protocol,node,prefix,work,explicit,a.timeout)
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  after_hash,after=common.fingerprint(prefix);doc['prefixAfterSha256']=after_hash;doc['prefixUnchanged']=before==after;doc['changedPaths']=[p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  try:doc.update(bind_inputs(before_inputs,input_snapshot(node,explicit)))
  except Exception as error:doc.update(inputsBefore=before_inputs,inputsUnchanged=False,inputError=str(error))
 doc['passed']=final_pass(doc);report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'prefixUnchanged':doc['prefixUnchanged'],'inputsUnchanged':doc.get('inputsUnchanged',False),'report':str(report)}));return 0 if doc['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
