#!/usr/bin/env python3
"""Owner-bridge Agent model input gate: three cases and clone negative.

Two synthetic DeepSeek HTTP cases plus real BlockAssembler over seven modeled
adapter cases; NOT provider SDK-decoder, screen or phone-initiator proof.
Explicit candidate; optional lookup override is applied once in natural series.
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
HERE=Path(__file__).resolve().parent;REPO=HERE.parents[3]
ORIGINAL='companion-agent-model-call.diff';LOOKUP='companion-lookup-answer-window.diff'
REL='node_modules/@deepseek-ai/dsh-llm/lib/index.js'
TEST=HERE/'reviewed-companion-agent-model.test.mjs'
ANCHOR='const request = deepFreeze(agent ? structuredClone({ system, messages, tools })'
REPLACEMENT='const request = deepFreeze(agent ? { system, messages, tools }'
TITLES=['public capability and Agent handle clone/freeze caller input and capture complete response',
'real DeepSeek tool response is return-only and rejects mixed Agent input before dispatch',
'real assembler requires explicit terminal finish and complete unique valid tool calls']

def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def failed_arm(common,run,negative=False):
 failures=1 if negative else 3
 if not common.accepted(run,3,failures):return False
 out=run.get('stdout','');expected=[('1',TITLES[0])] if negative else [(str(i+1),title) for i,title in enumerate(TITLES)]
 if re.findall(r'^not ok (\d+) - (.+)$',out,re.MULTILINE)!=expected:return False
 for n,title in expected:
  block=re.search(r'^not ok '+n+r' - [^\n]+\n(.*?)(?=^  \.\.\.)',out,re.MULTILINE|re.DOTALL)
  if block is None or not all(s in block[1] for s in ['ERR_ASSERTION','AssertionError']):return False
 if negative and 'Agent capture must not freeze caller-owned input' not in out:return False
 return not any(x in out+run.get('stderr','') for x in ['unhandledRejection','uncaughtException','MODULE_NOT_FOUND','LOADER_HOOK_MISS'])

def candidate_ports(chain,rt,prefix,candidate,lookup):
 ports=chain.load_ports(HERE/'port-map.txt',REPO)
 if lookup is not None:ports[LOOKUP]=lookup
 order,_=rt.select_dsh_patches(json.loads((REPO/'runtime/patches/pins.json').read_text(encoding='utf-8')),str(REPO/'runtime/patches'),'ohos')
 if LOOKUP not in ports:raise ValueError('Explicit or registered lookup candidate required')
 if order.index(LOOKUP)>=order.index(ORIGINAL):raise ValueError('Lookup must precede Agent model call naturally')
 overlay={};rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=overlay)
 if next((r['status'] for r in rows if r['patch']==LOOKUP),None)!='applies':raise ValueError('Lookup predecessor did not apply')
 raw=overlay.get(REL)
 if raw is None:raw=(prefix/REL).read_text(encoding='utf-8')
 parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
 if len(parsed)!=1 or parsed[0][0]!=REL or not parsed[0][1]:raise ValueError('Expected one nonempty LLM candidate target')
 fixed=rt.apply_hunks(raw,parsed[0][1],candidate.name)
 if fixed.count(ANCHOR)!=1:raise ValueError('Agent clone anchor missing/ambiguous')
 return overlay,raw,fixed,rows,ports[LOOKUP]

def input_paths(node,candidate,lookup,evidence):
 paths=evidence.input_paths(node)|{Path(__file__).resolve(),HERE/'test_validate_reviewed_companion_agent_model.py',TEST,candidate,
  HERE/'validate-reviewed-companion-chat.py',REPO/'runtime/tests/fixtures/companion-recall-engine.mjs',REPO/'runtime/patches'/ORIGINAL,
  REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json'}
 if lookup is not None:paths.add(lookup)
 paths.update((REPO/'runtime/bridge/dsh-go-bridge/lib').rglob('*.js'));return paths

def validate(common,evidence,gate,prefix,node,work,candidate,lookup,timeout):
 chain=common.load_chain();rt=chain.load_rtbuild(REPO)
 overlay,raw,fixed,rows,used_lookup=candidate_ports(chain,rt,prefix,candidate,lookup)
 sources={'baseline':raw,'fixed':fixed,'withoutClone':fixed.replace(ANCHOR,REPLACEMENT)};runs={}
 for name,source in sources.items():
  private=work/name;private.mkdir(exist_ok=False);state={**overlay,REL:source}
  run=gate.execute(node,evidence.memory_script(prefix,state,TEST,[REL]),prefix,private,timeout,common)
  run['hookEvidence']=evidence.parse_hook_evidence(run,prefix,state,[REL]);run['sourceSha256']=hashlib.sha256(source.encode()).hexdigest();runs[name]=run
 return {'predecessors':rows,'candidate':str(candidate),'candidateSha256':evidence.sha(candidate),
  'lookup':str(used_lookup),'lookupSha256':evidence.sha(used_lookup),'runs':runs,
  'negativeRule':{'old':ANCHOR,'new':REPLACEMENT},
  'passed':common.accepted(runs['fixed'],3) and failed_arm(common,runs['baseline']) and failed_arm(common,runs['withoutClone'],True) and all(r['hookEvidence']['passed'] for r in runs.values())}

def main(argv=None):
 common=load('agent_model_common',HERE/'validate-reviewed-ui.py');evidence=load('agent_model_evidence',HERE/'validate-reviewed-llm.py');gate=load('agent_model_runtime',HERE/'validate-reviewed-companion-chat.py')
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ['prefix','candidate','node','report','work-dir']:parser.add_argument('--'+name,type=common.absolute,required=True)
 parser.add_argument('--lookup-candidate',type=common.absolute);parser.add_argument('--timeout',type=float,default=90);args=parser.parse_args(argv)
 prefix,node=args.prefix.resolve(strict=True),args.node.resolve();candidate=args.candidate.resolve();lookup=args.lookup_candidate.resolve() if args.lookup_candidate else None;work,report=args.work_dir.resolve(),args.report.resolve()
 if args.timeout<=0 or not gate.isolated(prefix,work,report):parser.error('Fresh bidirectionally isolated work and external report required')
 doc={'schema':1,'passed':False,'prefix':str(prefix),'repo':str(REPO),'proofScope':__doc__};paths={Path(__file__).resolve(),node,candidate};before=None
 try:
  paths=input_paths(node,candidate,lookup,evidence);doc['inputsBefore']=evidence.snapshot_inputs(paths)
  if any('sha256' not in v for v in doc['inputsBefore'].values()):raise ValueError('Missing/unreadable input')
  digest,before=common.fingerprint(prefix);doc['prefixBeforeSha256']=digest;work.mkdir(parents=True,exist_ok=False)
  probe=subprocess.run([str(node),'-p','JSON.stringify({version:process.version,platform:process.platform,arch:process.arch,execPath:process.execPath})'],capture_output=True,encoding='utf-8',cwd=work,env=gate.environment(prefix,work,node),timeout=15)
  if probe.returncode:raise ValueError('Actual Node probe failed')
  doc['actualNode']=json.loads(probe.stdout)
  if not gate.supported_node(doc['actualNode']['version']):raise ValueError('Actual Node >=24.22.3 required')
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text())['version']!='0.2.3-alpha.2':raise ValueError('Clean alpha.2 prefix required')
  doc['result']=validate(common,evidence,gate,prefix,node,work,candidate,lookup,args.timeout)
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  try:afterpaths=input_paths(node,candidate,lookup,evidence)
  except (Exception,SystemExit) as error:afterpaths=paths;doc['inputEnumerationError']=str(error)
  doc['inputsAfter']=evidence.snapshot_inputs(paths|afterpaths);doc['inputsUnchanged'],doc['changedInputs']=evidence.compare_inputs(doc.get('inputsBefore',{}),doc['inputsAfter'])
  if doc.get('inputEnumerationError'):doc['inputsUnchanged']=False
  try:
   digest,after=common.fingerprint(prefix);doc['prefixAfterSha256']=digest;doc['prefixUnchanged']=before is not None and before==after;doc['changedPaths']=[] if before is None else [p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  except (Exception,SystemExit) as error:doc['prefixUnchanged']=False;doc['prefixCheckError']=str(error)
 doc['passed']=not doc.get('error') and doc['inputsUnchanged'] and doc['prefixUnchanged'] and doc.get('result',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'inputsUnchanged':doc['inputsUnchanged'],'prefixUnchanged':doc['prefixUnchanged'],'report':str(report)}));return 0 if doc['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
