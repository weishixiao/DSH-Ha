#!/usr/bin/env python3
"""Limited AUX6 real-adapter gate; remaining AUX contracts remain pending.

Six cases: extension bypass; stale400 retry isolation with ordinary positive;
after-fetch abort; exact auth failure; registration change during auth await;
abort after prepare before stream. Observer failure and Session isolation pending.
Visibility is exact-target append-only export, never a business implementation.
"""
import argparse
import hashlib
import importlib.util
import json
import re
from pathlib import Path
import subprocess
import sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
TEST=HERE/'reviewed-companion-aux.test.mjs'
DEEP='node_modules/@deepseek-ai/dsh-llm-deepseek/lib/index.js'
APPEND='\nexport { RequestFiles };\n'
LLM='node_modules/@deepseek-ai/dsh-llm/lib/index.js'
CONTROL_RULES={
 'withoutRegistrationIdentity':('if (this.adapters.get(config.provider) !== registration) throw new LlmError("Auxiliary provider registration changed", "COMPANION_AUXILIARY_STALE");','/* negative control: omit registration identity check */'),
 'withoutPreStreamGuard':('used = true;\n\t\t\t\t\tguard();','used = true;\n\t\t\t\t\t/* negative control: omit synchronous pre-stream guard */'),
}

def controls(source):
 result={'fixed':source}
 for name,(old,new) in CONTROL_RULES.items():
  if source.count(old)!=1:raise ValueError('Negative-control anchor missing/ambiguous: '+name)
  result[name]=source.replace(old,new)
 return result

def negative_accepted(common,name,run):
 if not common.accepted(run,6,1):return False
 output=run.get('stdout','')
 expected={'withoutRegistrationIdentity':(5,'registration changed during actual auth await rejects stale before fetch'),
           'withoutPreStreamGuard':(6,'abort after prepare but before stream preserves exact reason and performs no auth or fetch')}[name]
 if re.findall(r'^not ok (\d+) - (.+)$',output,re.MULTILINE)!=[(str(expected[0]),expected[1])]:return False
 block=re.search(r'^not ok '+str(expected[0])+r' - [^\n]+\n(.*?)(?=^  \.\.\.)',output,re.MULTILINE|re.DOTALL)
 if block is None or not all(x in block[1] for x in ('ERR_ASSERTION','AssertionError')):return False
 if any(x in output+run.get('stderr','') for x in ('unhandledRejection','uncaughtException','MODULE_NOT_FOUND','LOADER_HOOK_MISS')):return False
 if name=='withoutPreStreamGuard' and 'Missing expected exception' not in block[1]:return False
 return True

def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def visibility(source):
 if source.count('var RequestFiles = class')!=1:raise ValueError('Real RequestFiles class missing/ambiguous')
 if 'export { RequestFiles };' in source:raise ValueError('Input already contains test visibility export')
 return source+APPEND

def inputs(candidates,node,gate,evidence):
 paths=gate.collect_inputs(candidates,node,evidence)
 paths.update([Path(__file__).resolve(),HERE/'test_validate_reviewed_companion_aux.py',TEST,
               HERE/'validate-reviewed-companion-chat.py',
               REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json',
               REPO/'runtime/locks/dsh-0.2.3-alpha.2/package.json'])
 return paths

def validate(common,evidence,gate,prefix,node,work,candidates,timeout):
 chain=common.load_chain();rt=chain.load_rtbuild(REPO);ports=chain.load_ports(HERE/'port-map.txt',REPO)
 overlay,targets,stages=gate.stage_sources(chain,rt,prefix,ports,candidates)
 raw=overlay.get(DEEP)
 if raw is None:raise ValueError('Strict staged DeepSeek target absent')
 exposed=visibility(raw)
 state={**overlay,DEEP:exposed}
 if DEEP not in targets:raise ValueError('Exact visibility target must also be a checked hook target')
 runs={}
 for name,llm_source in controls(overlay[LLM]).items():
  state={**overlay,DEEP:exposed,LLM:llm_source}
  private=work/name;private.mkdir(exist_ok=False)
  script=evidence.memory_script(prefix,state,TEST,targets)
  run=gate.execute(node,script,prefix,private,timeout,common)
  if LLM not in targets:raise ValueError('Mutated LLM must also be an exact checked hook target')
  run['hookEvidence']=evidence.parse_hook_evidence(run,prefix,state,targets)
  run['llmSourceSha256']=hashlib.sha256(llm_source.encode()).hexdigest()
  runs[name]=run
 passed=common.accepted(runs['fixed'],6) and all(r['hookEvidence']['passed'] for r in runs.values())
 passed=passed and all(negative_accepted(common,name,runs[name]) for name in CONTROL_RULES)
 return {'stages':stages,'run':runs['fixed'],'runs':runs,'controlRules':CONTROL_RULES,
   'visibility':{'target':DEEP,'operation':'append-only','append':APPEND,
     'beforeSha256':hashlib.sha256(raw.encode()).hexdigest(),
     'afterSha256':hashlib.sha256(exposed.encode()).hexdigest(),
     'unchangedOriginalPrefix':exposed[:-len(APPEND)]==raw},'passed':passed}

def main(argv=None):
 common=load('aux_common',HERE/'validate-reviewed-ui.py');evidence=load('aux_evidence',HERE/'validate-reviewed-llm.py');gate=load('aux_stage',HERE/'validate-reviewed-companion-chat.py')
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ['prefix','node','report','work-dir']+[key+'-candidate' for key,_ in gate.STAGES]:parser.add_argument('--'+name,type=common.absolute,required=True)
 parser.add_argument('--timeout',type=float,default=90);args=parser.parse_args(argv)
 prefix,node=args.prefix.resolve(strict=True),args.node.resolve();work,report=args.work_dir.resolve(),args.report.resolve()
 if args.timeout<=0 or not gate.isolated(prefix,work,report):parser.error('Fresh external work with bidirectional prefix isolation required')
 candidates={key:getattr(args,key+'_candidate').resolve() for key,_ in gate.STAGES}
 doc={'schema':1,'passed':False,'prefix':str(prefix),'repo':str(REPO),
  'proofScope':'Only AUX6: extension bypass, real retry spy and ordinary positive, after-fetch abort, exact auth failure, registration identity during auth await, pre-stream abort. Synthetic HTTP/file metadata; no provider/device proof.',
  'remainingContracts':'Auxiliary observer failure, registration change before stream, real same-session history/tool isolation and broader owner-route matrix remain pending; no full AUX contract claim'}
 paths={Path(__file__).resolve(),node};before=None
 try:
  paths=inputs(candidates,node,gate,evidence);doc['inputsBefore']=evidence.snapshot_inputs(paths)
  if any('sha256' not in value for value in doc['inputsBefore'].values()):raise ValueError('Missing/unreadable input')
  digest,before=common.fingerprint(prefix);doc['prefixBeforeSha256']=digest
  work.mkdir(parents=True,exist_ok=False)
  probe=subprocess.run([str(node),'-p','JSON.stringify({version:process.version,platform:process.platform,arch:process.arch,execPath:process.execPath})'],capture_output=True,encoding='utf-8',cwd=work,env=gate.environment(prefix,work,node),timeout=15)
  if probe.returncode:raise ValueError('Actual Node probe failed')
  doc['actualNode']=json.loads(probe.stdout)
  if not gate.supported_node(doc['actualNode']['version']):raise ValueError('Actual Node >=24.22.3 required')
  version=json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
  if version!='0.2.3-alpha.2':raise ValueError('Pristine alpha.2 prefix required')
  doc['dshVersion']=version;doc['result']=validate(common,evidence,gate,prefix,node,work,candidates,args.timeout)
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  try:afterpaths=inputs(candidates,node,gate,evidence)
  except (Exception,SystemExit) as error:afterpaths=paths;doc['inputEnumerationError']=str(error)
  doc['inputsAfter']=evidence.snapshot_inputs(paths|afterpaths);doc['inputsUnchanged'],doc['changedInputs']=evidence.compare_inputs(doc.get('inputsBefore',{}),doc['inputsAfter'])
  if doc.get('inputEnumerationError'):doc['inputsUnchanged']=False
  try:
   digest,after=common.fingerprint(prefix);doc['prefixAfterSha256']=digest;doc['prefixUnchanged']=before is not None and before==after
   doc['changedPaths']=[] if before is None else [p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  except (Exception,SystemExit) as error:doc['prefixUnchanged']=False;doc['prefixCheckError']=str(error)
 doc['passed']=not doc.get('error') and doc['inputsUnchanged'] and doc['prefixUnchanged'] and doc.get('result',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')
 print(json.dumps({'passed':doc['passed'],'inputsUnchanged':doc['inputsUnchanged'],'prefixUnchanged':doc['prefixUnchanged'],'report':str(report)}));return 0 if doc['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
