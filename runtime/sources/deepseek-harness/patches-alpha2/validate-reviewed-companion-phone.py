#!/usr/bin/env python3
"""PHONE3 real-engine contract and explicit mutation discrimination only.

No replay/compaction/device claim. Uses the readonly five-stage chat helper;
all business assertions run on real AgentLoop/DeepSeek/production phone context.
The single-guard deletion is observational: abort propagation still protects it.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
TEST=HERE/'reviewed-companion-phone.test.mjs'
BRIDGE=REPO/'runtime/bridge/dsh-go-bridge/lib/companion/prompt-context.js'
LLM='node_modules/@deepseek-ai/dsh-llm/lib/index.js'
NEGATIVE_MARKER='DSH_PHONE_NEGATIVE_BRIDGE_V1 '
TITLES={1:'actual main loop sends the exact phone JSON once, then zero times for empty; Session keeps original humans',
2:'actual unmarked auxiliary LlmRuntime calls cannot inherit an active phone selection',
3:'control received during actual provider credential await prevents the physical POST'}
RULES={
'withoutSelection':('const request = context.forRequest(agent, adapterOptions);','const request = adapterOptions;'),
'unmarkedLeaksSelection':('if (isAgentLoopRequest(options)) {','if (true) {'),
'withoutPostAuthPhoneGuard':('phone.context.guardRequest(phone.agent, options);','/* negative: skip phone post-auth guard */')}
ABORT_ANCHOR='const signal = current.phoneAbort && options.signal ? AbortSignal.any([options.signal, current.phoneAbort.signal])\n        : current.phoneAbort?.signal ?? options.signal;'
ABORT_REPLACEMENT='const signal = options.signal;'

def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def mutations(source,bridge):
 result={'fixed':source}
 for name,(old,new) in RULES.items():
  if source.count(old)!=1:raise ValueError('Mutation anchor missing/ambiguous: '+name)
  result[name]=source.replace(old,new)
 if bridge.count(ABORT_ANCHOR)!=1:raise ValueError('Bridge abort mutation anchor missing/ambiguous')
 result['withoutAbortAndGuard']=result['withoutPostAuthPhoneGuard']
 return result,bridge.replace(ABORT_ANCHOR,ABORT_REPLACEMENT)

def negative_accepted(common,name,run):
 expected={'withoutSelection':[1,3],'unmarkedLeaksSelection':[2],'withoutAbortAndGuard':[3]}[name]
 if not common.accepted(run,3,len(expected)):return False
 output=run.get('stdout','')
 if re.findall(r'^not ok (\d+) - (.+)$',output,re.MULTILINE)!=[(str(n),TITLES[n]) for n in expected]:return False
 if any(x in output+run.get('stderr','') for x in ['unhandledRejection','uncaughtException','MODULE_NOT_FOUND','LOADER_HOOK_MISS']):return False
 for n in expected:
  b=re.search(r'^not ok '+str(n)+r' - [^\n]+\n(.*?)(?=^  \.\.\.)',output,re.MULTILINE|re.DOTALL)
  if b is None:return False
  if not all(x in b[1] for x in ['ERR_ASSERTION','AssertionError']):return False
  if n==1 and not all(x in b[1] for x in ['0 !== 1','strictEqual']):return False
  if n==2 and not all(x in b[1] for x in ['A03_PHONE_SELECTED','doesNotMatch']):return False
  if n==3 and not all(x in b[1] for x in ['the retired selected block must not reach fetch after the await','1 !== 0','strictEqual']):return False
 return True

def inputs(candidates,node,gate):
 paths=gate.collect_inputs(candidates,node,load('phone_input_evidence',HERE/'validate-reviewed-llm.py'))
 paths.update([Path(__file__).resolve(),HERE/'test_validate_reviewed_companion_phone.py',TEST,
  HERE/'validate-reviewed-companion-chat.py',REPO/'runtime/tests/companion-phone-memory-integration.test.mjs',BRIDGE,
  REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json',REPO/'runtime/locks/dsh-0.2.3-alpha.2/package.json'])
 return paths

def bridge_hook(source):
 digest=hashlib.sha256(source.encode()).hexdigest()
 return ("import {registerHooks as negativeHooks} from 'node:module';let bridgeHits=0;"
  +"negativeHooks({load(url,ctx,next){if(decodeURIComponent(url)==="+json.dumps(BRIDGE.as_uri())+"){bridgeHits++;const original=next(url,ctx);return {...original,shortCircuit:true,source:"+json.dumps(source,ensure_ascii=True)+"};}return next(url,ctx);}});"
  +"process.on('exit',()=>{console.log("+json.dumps(NEGATIVE_MARKER)+"+JSON.stringify({hits:bridgeHits,sha256:"+json.dumps(digest)+"}));if(bridgeHits!==1)process.exitCode=1;});\n")

def bridge_evidence(run,source):
 lines=[line[len(NEGATIVE_MARKER):] for line in run.get('stdout','').splitlines() if line.startswith(NEGATIVE_MARKER)]
 try:return len(lines)==1 and json.loads(lines[0])=={'hits':1,'sha256':hashlib.sha256(source.encode()).hexdigest()}
 except (ValueError,TypeError):return False

def validate(common,evidence,gate,prefix,node,work,candidates,timeout):
 chain=common.load_chain();rt=chain.load_rtbuild(REPO);ports=chain.load_ports(HERE/'port-map.txt',REPO)
 overlay,targets,stages=gate.stage_sources(chain,rt,prefix,ports,candidates)
 bridge=BRIDGE.read_text(encoding='utf-8');arms,mutant_bridge=mutations(overlay[LLM],bridge);runs={}
 for name,source in arms.items():
  private=work/name;private.mkdir(exist_ok=False)
  state={**overlay,LLM:source};script=evidence.memory_script(prefix,state,TEST,targets)
  if name=='withoutAbortAndGuard':script=bridge_hook(mutant_bridge)+script
  run=gate.execute(node,script,prefix,private,timeout,common)
  run['hookEvidence']=evidence.parse_hook_evidence(run,prefix,state,targets)
  if name=='withoutAbortAndGuard':run['bridgeMutationEvidence']=bridge_evidence(run,mutant_bridge)
  runs[name]=run
 passed=common.accepted(runs['fixed'],3) and common.accepted(runs['withoutPostAuthPhoneGuard'],3)
 passed=passed and all(r['hookEvidence']['passed'] for r in runs.values())
 passed=passed and all(negative_accepted(common,n,runs[n]) for n in ['withoutSelection','unmarkedLeaksSelection','withoutAbortAndGuard'])
 passed=passed and runs['withoutAbortAndGuard']['bridgeMutationEvidence']
 return {'stages':stages,'runs':runs,'passed':passed,'singleGuardObservation':'3/3 expected: production phoneAbort propagation independently prevents stale physical dispatch; not proof the deleted synchronous guard is unnecessary',
 'mutationRules':RULES,'bridgeMutation':{'anchor':ABORT_ANCHOR,'replacement':ABORT_REPLACEMENT,'beforeSha256':hashlib.sha256(bridge.encode()).hexdigest(),'afterSha256':hashlib.sha256(mutant_bridge.encode()).hexdigest()}}

def main(argv=None):
 common=load('phone_common',HERE/'validate-reviewed-ui.py');evidence=load('phone_evidence',HERE/'validate-reviewed-llm.py');gate=load('phone_stage',HERE/'validate-reviewed-companion-chat.py')
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ['prefix','node','report','work-dir']+[key+'-candidate' for key,_ in gate.STAGES]:parser.add_argument('--'+name,type=common.absolute,required=True)
 parser.add_argument('--timeout',type=float,default=90);a=parser.parse_args(argv)
 prefix,node=a.prefix.resolve(strict=True),a.node.resolve();work,report=a.work_dir.resolve(),a.report.resolve()
 if a.timeout<=0 or not gate.isolated(prefix,work,report):parser.error('Fresh external work, bidirectional prefix isolation required')
 candidates={key:getattr(a,key+'_candidate').resolve() for key,_ in gate.STAGES}
 doc={'schema':1,'passed':False,'prefix':str(prefix),'proofScope':'Only original first three phone integration cases: nonempty exact once/Session original, unmarked isolation, control during auth await; no replay/compaction/device or independent recall/aux claim'}
 paths={Path(__file__).resolve(),node};before=None
 try:
  paths=inputs(candidates,node,gate);doc['inputsBefore']=evidence.snapshot_inputs(paths)
  if any('sha256' not in x for x in doc['inputsBefore'].values()):raise ValueError('Missing/unreadable input')
  h,before=common.fingerprint(prefix);doc['prefixBeforeSha256']=h;work.mkdir(parents=True,exist_ok=False)
  probe=subprocess.run([str(node),'-p','JSON.stringify({version:process.version,platform:process.platform,arch:process.arch,execPath:process.execPath})'],encoding='utf-8',capture_output=True,cwd=work,env=gate.environment(prefix,work,node),timeout=15)
  if probe.returncode:raise ValueError('Actual Node probe failed')
  doc['actualNode']=json.loads(probe.stdout)
  if not gate.supported_node(doc['actualNode']['version']):raise ValueError('Node>=24.22.3 required')
  version=json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
  if version!='0.2.3-alpha.2':raise ValueError('Clean alpha.2 prefix required')
  doc['dshVersion']=version;doc['result']=validate(common,evidence,gate,prefix,node,work,candidates,a.timeout)
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  try:afterpaths=inputs(candidates,node,gate)
  except (Exception,SystemExit) as error:afterpaths=paths;doc['inputEnumerationError']=str(error)
  doc['inputsAfter']=evidence.snapshot_inputs(paths|afterpaths);doc['inputsUnchanged'],doc['changedInputs']=evidence.compare_inputs(doc.get('inputsBefore',{}),doc['inputsAfter'])
  if doc.get('inputEnumerationError'):doc['inputsUnchanged']=False
  try:
   h,after=common.fingerprint(prefix);doc['prefixAfterSha256']=h;doc['prefixUnchanged']=before is not None and before==after
   doc['changedPaths']=[] if before is None else [p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  except (Exception,SystemExit) as error:doc['prefixUnchanged']=False;doc['prefixError']=str(error)
 doc['passed']=not doc.get('error') and doc['inputsUnchanged'] and doc['prefixUnchanged'] and doc.get('result',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')
 print(json.dumps({'passed':doc['passed'],'inputsUnchanged':doc['inputsUnchanged'],'prefixUnchanged':doc['prefixUnchanged'],'report':str(report)}));return 0 if doc['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
