#!/usr/bin/env python3
"""Four actual SDK lookup-window/request-budget cases; not HTTP bridge acceptance."""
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
LLM='node_modules/@deepseek-ai/dsh-llm/lib/index.js'
DEEP='node_modules/@deepseek-ai/dsh-llm-deepseek/lib/index.js'
ORIGINAL='companion-lookup-answer-window.diff'
CANDIDATE_SHA='9206d090a902b0217fde528ea3f5c098700a88cff466c6dabd17cc68c54173e5'
TEST=HERE/'reviewed-lookup-answer-window.test.mjs'
NAMES=['actual DeepSeek prepared lookup answer captures model window and checks real provider body before one POST', 'actual DeepSeek budget rejection and cancellation in request check stop before physical POST', 'actual generic prepared call captures nullable/model window and estimates frozen plain input without transport secrets', 'actual generic request budget false and callback cancellation both stop before handoff or adapter stream']


def sha(raw):return hashlib.sha256(raw).hexdigest()
def load(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m


def snapshot(node,candidate):
 paths={Path(__file__).resolve(),TEST,node,candidate,HERE/'list-patch-drift.py',HERE/'validate-reviewed-terminal.py',HERE/'validate-reviewed-tools-protocol.py',REPO/'runtime/tests/fixtures/companion-recall-engine.mjs',HERE/'test_validate_reviewed_lookup_answer_window.py',REPO/'runtime/lib/rtbuild.py',HERE/'port-map.txt',REPO/'runtime/patches/pins.json',REPO/'runtime/patches/series'}
 paths.update((REPO/'runtime/patches').rglob('*.diff'));paths.update(HERE.rglob('*.diff'))
 files={str(p.resolve()):sha(p.read_bytes()) for p in sorted(paths)}
 return {'files':files,'sha256':sha(json.dumps(files,sort_keys=True).encode())}


def bind(before,after):return {'inputsBefore':before,'inputsAfter':after,'inputsUnchanged':before==after,'changedInputs':[p for p in sorted(before['files'].keys()|after['files'].keys()) if before['files'].get(p)!=after['files'].get(p)]}


def stage(chain,rt,prefix,ports,candidate):
 before={};rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=before)
 parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
 if len(parsed)!=2 or {r for r,_ in parsed}!={LLM,DEEP} or any(not h for _,h in parsed):raise ValueError('Complete two-target lookup-window candidate required')
 fixed=dict(before)
 for relative,hunks in parsed:
  raw=before.get(relative)
  if raw is None:raw=(prefix/relative).read_text(encoding='utf-8',errors='surrogateescape')
  fixed[relative]=rt.apply_hunks(raw,hunks,candidate.name)
 negative=dict(fixed)
 # Only the original Deep provider request-budget check is removed.
 token='if (auxiliary.observer.checkRequest?.(init.body, "provider-request") === false) throw new LlmError("Lookup answer input exceeds its request budget", "COMPANION_LOOKUP_INPUT_LIMIT");'
 if negative[DEEP].count(token)!=1:raise ValueError('Deep request-check negative must match exactly once')
 negative[DEEP]=negative[DEEP].replace(token,'',1)
 baseline=dict(before)
 for relative in (LLM,DEEP):
  if relative not in baseline:baseline[relative]=(prefix/relative).read_text(encoding='utf-8')
 return {'baseline':baseline,'fixed':fixed,'negative':negative},rows


def script_for(prefix,overlay,work):
 modules={unquote((prefix/r).as_uri()).casefold():{'source':s,'format':'commonjs' if r.endswith('.cjs') else 'module'} for r,s in overlay.items() if r.endswith(('.js','.mjs','.cjs'))}
 return ("import{registerHooks}from'node:module';const modules="+json.dumps(modules,ensure_ascii=True)+';const counts={};\n'
 +"registerHooks({load(u,c,n){const key=decodeURIComponent(u).toLowerCase();if(Object.hasOwn(modules,key)){counts[key]=(counts[key]||0)+1;return{...modules[key],shortCircuit:true};}return n(u,c);}});\n"
 +"process.on('exit',()=>console.log('# LOOKUP_WINDOW_HOOK '+JSON.stringify(counts)));\n"
 +'await import('+json.dumps(TEST.as_uri())+');\n')


def accepted(run,arm):
 failures=run.get('failures',{})
 expected=set() if arm=='fixed' else set(NAMES) if arm=='baseline' else set(NAMES[:2])
 def diagnostic(name,row):
  text=row.get('diagnostic','')
  if row.get('code')!='ERR_ASSERTION':return False
  if name==NAMES[0]:
   return ("expected: 8192" in text and 'undefined' in text) if arm=='baseline' else '0 !== 1' in text
  if name==NAMES[1]:return 'Missing expected rejection.' in text and "operator: 'rejects'" in text
  if name==NAMES[2]:return 'undefined' in text and 'null' in text and "operator: 'strictEqual'" in text
  if name==NAMES[3]:return 'Missing expected exception.' in text and "operator: 'throws'" in text
  return False
 return (not run.get('error') and run.get('exitCode')==(0 if arm=='fixed' else 1)
  and run.get('counts')=={'tests':4,'pass':4-len(expected),'fail':len(expected),'skipped':0,'cancelled':0,'todo':0}
  and run.get('hooksPassed') is True and set(failures)==expected
  and all(diagnostic(name,row) for name,row in failures.items()))


def execute(common,protocol,node,prefix,work,overlay,arm,timeout):
 temp=(work/arm).resolve()
 if temp.is_relative_to(prefix):raise ValueError('Work inside prefix')
 temp.mkdir(parents=True,exist_ok=True)
 args=[str(node),'--test-reporter=tap','--input-type=module','-']
 try:
  p=subprocess.run(args,input=script_for(prefix,overlay,temp),cwd=temp,env=common.clean_environment(prefix,temp),capture_output=True,encoding='utf-8',errors='replace',timeout=timeout)
  run={'argv':args,'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  try:
   run['counts']=common.tap_counts(p.stdout);run['failures']=protocol.failures(p.stdout)
   records=re.findall(r'^# LOOKUP_WINDOW_HOOK (.+)$',p.stdout,re.M)
   if len(records)!=1:raise ValueError('Missing/duplicate hooks')
   hits=json.loads(records[0]);run['moduleHookCounts']=hits
   checks={r:{'expected':1,'actual':hits.get(unquote((prefix/r).as_uri()).casefold(),0)} for r in (LLM,DEEP)}
   run['targetHooks']=checks;run['hooksPassed']=all(v['actual']==1 for v in checks.values())
  except (ValueError,KeyError) as error:run['error']=str(error)
 except subprocess.TimeoutExpired:run={'exitCode':None,'error':'outer timeout not negative evidence'}
 run['overlaySha256']={r:sha(s.encode('utf-8',errors='surrogateescape')) for r,s in sorted(overlay.items())};run['passed']=accepted(run,arm);return run


def final_pass(doc):return not doc.get('error') and doc.get('inputsUnchanged') is True and doc.get('prefixUnchanged') is True and doc.get('validation',{}).get('passed',False)


def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ('prefix','node','candidate','report','work-dir'):parser.add_argument('--'+name,type=absolute,required=True)
 parser.add_argument('--timeout',type=float,default=45);a=parser.parse_args(argv)
 prefix,node,candidate=(p.resolve(strict=True) for p in (a.prefix,a.node,a.candidate));work,report=a.work_dir.resolve(),a.report.resolve()
 if a.timeout<=0 or work.exists() or work.is_relative_to(prefix) or prefix.is_relative_to(work) or report.is_relative_to(prefix):parser.error('Fresh external disjoint work/report required')
 inputs_before=snapshot(node,candidate);common=load(HERE/'validate-reviewed-terminal.py','lookup_window_common');protocol=load(HERE/'validate-reviewed-tools-protocol.py','lookup_window_protocol');before_hash,before=common.fingerprint(prefix)
 doc={'schema':1,'scope':'Four actual LlmRuntime and DeepSeek/generic prepared SDK window/request-budget cases; real adapters/Host, controlled transport only; no bridge lifecycle claim','prefix':str(prefix),'node':str(node),'prefixBeforeSha256':before_hash,'passed':False}
 try:
  version=subprocess.run([str(node),'--version'],capture_output=True,encoding='utf-8',env=common.clean_environment(prefix,work),timeout=10);doc['actualNodeVersion']=version.stdout.strip()
  if version.returncode or doc['actualNodeVersion']!='v24.22.3':raise ValueError('Exact official Node24.22.3 required')
  if sha(candidate.read_bytes())!=CANDIDATE_SHA:raise ValueError('Frozen explicit lookup-window candidate changed')
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha.2')
  chain=load(HERE/'list-patch-drift.py','lookup_window_chain');rt=chain.load_rtbuild(REPO);ports=chain.load_ports(HERE/'port-map.txt',REPO)
  arms,rows=stage(chain,rt,prefix,ports,candidate);work.mkdir(parents=True)
  runs={arm:execute(common,protocol,node,prefix,work,ov,arm,a.timeout) for arm,ov in arms.items()}
  doc['validation']={'candidateSha256':CANDIDATE_SHA,'predecessors':rows,'arms':runs,'passed':all(r['passed'] for r in runs.values())}
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  after_hash,after=common.fingerprint(prefix);doc['prefixAfterSha256']=after_hash;doc['prefixUnchanged']=before==after;doc['changedPaths']=[p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  try:doc.update(bind(inputs_before,snapshot(node,candidate)))
  except Exception as error:doc.update(inputsBefore=inputs_before,inputsUnchanged=False,inputError=str(error))
 doc['passed']=final_pass(doc);report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'prefixUnchanged':doc['prefixUnchanged'],'inputsUnchanged':doc.get('inputsUnchanged',False),'report':str(report)}));return 0 if doc['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
