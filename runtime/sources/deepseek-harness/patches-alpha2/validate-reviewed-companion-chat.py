#!/usr/bin/env python3
"""Three ordinary AgentLoop chat-receipt cases on explicit five-delta inputs.

This proves only combined ordinary chat success/HTTP500/user-cancel behavior.
Phone/aux/recall candidates are explicit pending prerequisites, NOT independently
accepted by this gate. Real engine/marked requests/guards stay intact; fetch only
returns synthetic SSE. Requires actual Node >=24.22.3 and a fresh external work.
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
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
TEST=HERE/'reviewed-companion-chat.test.mjs'
STAGES=[('recall','zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-companion-recall-gates.diff'),
        ('signals','zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-companion-signals.diff'),
        ('phone','companion-phone-memory-request.diff'),('aux','companion-auxiliary-single-request.diff'),
        ('chat','companion-chat-usage-receipts.diff')]
NODE_MARKER='DSH_COMPANION_CHAT_NODE_V1 '

def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def supported_node(version):
 m=re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)',version)
 return m is not None and tuple(map(int,m.groups())) >= (24,22,3)

def isolated(prefix,work,report):
 return not (work.is_relative_to(prefix) or prefix.is_relative_to(work)
             or report.is_relative_to(prefix) or report==work or work.exists())

def environment(prefix,work,node):
 # No inherited credential/provider/proxy/Node-injection state. SystemRoot is
 # needed by Windows' native loader; PATH is a fixed local runtime/system path.
 env={}
 for key in ['SystemRoot','WINDIR','COMSPEC','PATHEXT','LANG','LC_ALL','TZ']:
  if key in os.environ:env[key]=os.environ[key]
 system=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32'
 env['PATH']=str(node.parent)+(os.pathsep+str(system) if os.name=='nt' else os.pathsep+'/usr/bin:/bin')
 env.update(DSH_PREFIX=str(prefix),DSH_TEST_PREFIX=str(prefix),TMP=str(work),TEMP=str(work),TMPDIR=str(work),DSH_HOME=str(work/'home'))
 return env

def execute(node,script,prefix,work,timeout,common):
 try:
  run=subprocess.run([str(node),'--test-reporter=tap','--input-type=module','-'],input=script,
   encoding='utf-8',errors='replace',capture_output=True,cwd=work,env=environment(prefix,work,node),timeout=timeout)
  result={'exitCode':run.returncode,'stdout':run.stdout,'stderr':run.stderr}
  try:result['counts']=common.counts(run.stdout)
  except ValueError as error:result['error']=str(error)
  return result
 except subprocess.TimeoutExpired:return {'exitCode':None,'error':'test timeout'}

def collect_inputs(candidates,node,evidence):
 paths=evidence.input_paths(node)
 paths.update([Path(__file__).resolve(),HERE/'test_validate_reviewed_companion_chat.py',TEST,
               REPO/'runtime/tests/fixtures/companion-recall-engine.mjs'])
 paths.update(candidates.values())
 paths.update((REPO/'runtime/bridge/dsh-go-bridge/lib').rglob('*.js'))
 for _,original in STAGES:paths.add(REPO/'runtime/patches'/original)
 return paths

def stage_sources(chain,rt,prefix,ports,candidates):
 explicit=dict(ports)
 pins=json.loads((REPO/'runtime/patches/pins.json').read_text(encoding='utf-8'))
 natural,_=rt.select_dsh_patches(pins,str(REPO/'runtime/patches'),'ohos')
 selected=[original for _,original in STAGES]
 if [name for name in natural if name in selected]!=selected:
  raise ValueError('Explicit stages differ from natural selected series order')
 explicit.update({original:candidates[key] for key,original in STAGES})
 previous={};records=[];final=None;chat_targets=[]
 for key,original in STAGES:
  before={}
  rows=chain.walk(rt,REPO,prefix,'ohos',ports=explicit,strict_ports=True,stop_before=original,overlay_out=before)
  candidate=candidates[key];parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
  targets=[rel for rel,_ in parsed]
  if not parsed or len(targets)!=len(set(targets)) or any(not hs for _,hs in parsed):raise ValueError('Empty/repeated stage candidate')
  for rel,_ in parsed:
   if rel not in before:before[rel]=(prefix/rel).read_text(encoding='utf-8')
  after=dict(before)
  for rel,hs in parsed:after[rel]=rt.apply_hunks(after[rel],hs,candidate.name)
  # Each next natural stop replays earlier explicit deltas through the common
  # scanner. Record whether intervening patches changed their target bytes.
  retained={rel:{'previousAfterSha256':hashlib.sha256(text.encode()).hexdigest(),
                 'currentBeforeSha256':hashlib.sha256(before.get(rel,(prefix/rel).read_text(encoding='utf-8')).encode()).hexdigest()}
            for rel,text in previous.items()}
  records.append({'stage':key,'original':original,'candidate':str(candidate),'candidateSha256':hashlib.sha256(candidate.read_bytes()).hexdigest(),
    'predecessors':rows,'targets':[{ 'path':rel,'hunks':len(hs),'beforeSha256':hashlib.sha256(before[rel].encode()).hexdigest(),
                 'afterSha256':hashlib.sha256(after[rel].encode()).hexdigest()} for rel,hs in parsed],
    'adjacentSourceIdentity':retained})
  previous={rel:after[rel] for rel,_ in parsed};final=after
  if key=='chat':chat_targets=targets
 return final,chat_targets,records

def validate(common,evidence,prefix,node,work,candidates,timeout):
 chain=common.load_chain();rt=chain.load_rtbuild(REPO);ports=chain.load_ports(HERE/'port-map.txt',REPO)
 overlay,targets,stages=stage_sources(chain,rt,prefix,ports,candidates)
 script='console.log('+json.dumps(NODE_MARKER)+"+JSON.stringify({version:process.version,platform:process.platform,arch:process.arch,execPath:process.execPath}));\n"
 script+=evidence.memory_script(prefix,overlay,TEST,targets)
 run=execute(node,script,prefix,work,timeout,common)
 run['hookEvidence']=evidence.parse_hook_evidence(run,prefix,overlay,targets)
 markers=[line[len(NODE_MARKER):] for line in run.get('stdout','').splitlines() if line.startswith(NODE_MARKER)]
 actual=json.loads(markers[0]) if len(markers)==1 else {}
 return {'stages':stages,'run':run,'actualNode':actual,
         'passed':common.accepted(run,3) and run['hookEvidence']['passed'] and supported_node(actual.get('version',''))}

def main(argv=None):
 common=load('chat_common',HERE/'validate-reviewed-ui.py');evidence=load('chat_evidence',HERE/'validate-reviewed-llm.py')
 parser=argparse.ArgumentParser(description=__doc__)
 for key in ['prefix','node','report','work-dir']+[s+'-candidate' for s,_ in STAGES]:parser.add_argument('--'+key,type=common.absolute,required=True)
 parser.add_argument('--timeout',type=float,default=90);args=parser.parse_args(argv)
 prefix,node=args.prefix.resolve(strict=True),args.node.resolve();work,report=args.work_dir.resolve(),args.report.resolve()
 if args.timeout<=0 or not isolated(prefix,work,report):parser.error('Fresh work and report must be outside prefix in both directions')
 candidates={key:getattr(args,key+'_candidate').resolve() for key,_ in STAGES}
 doc={'schema':1,'repo':str(REPO),'prefix':str(prefix),'passed':False,
  'proofScope':'Only three ordinary real AgentLoop chat receipt cases on explicit combined recall/signals/phone/aux/chat inputs; NOT independent recall/signals/phone/aux acceptance; synthetic fetchmock, no real provider or device'}
 paths={Path(__file__).resolve(),node};before=None
 try:
  paths=collect_inputs(candidates,node,evidence);doc['inputsBefore']=evidence.snapshot_inputs(paths)
  if any('sha256' not in v for v in doc['inputsBefore'].values()):raise ValueError('Missing/unreadable input')
  before_hash,before=common.fingerprint(prefix);doc['prefixBeforeSha256']=before_hash
  work.mkdir(parents=True,exist_ok=False)
  probe=subprocess.run([str(node),'-p','JSON.stringify({version:process.version,platform:process.platform,arch:process.arch,execPath:process.execPath})'],
       capture_output=True,encoding='utf-8',cwd=work,env=environment(prefix,work,node),timeout=15)
  if probe.returncode!=0:raise ValueError('Node probe failed: '+probe.stderr[-500:])
  doc['nodeProbe']=json.loads(probe.stdout)
  if not supported_node(doc['nodeProbe']['version']):raise ValueError('Actual Node must be >=24.22.3')
  version=json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
  if version!='0.2.3-alpha.2':raise ValueError('Requires pristine alpha.2 prefix')
  doc['dshVersion']=version
  doc['result']=validate(common,evidence,prefix,node,work,candidates,args.timeout)
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  try:after_paths=collect_inputs(candidates,node,evidence)
  except (Exception,SystemExit) as error:after_paths=paths;doc['inputEnumerationError']=str(error)
  doc['inputsAfter']=evidence.snapshot_inputs(paths|after_paths)
  doc['inputsUnchanged'],doc['changedInputs']=evidence.compare_inputs(doc.get('inputsBefore',{}),doc['inputsAfter'])
  if doc.get('inputEnumerationError'):doc['inputsUnchanged']=False
  try:
   after_hash,after=common.fingerprint(prefix);doc['prefixAfterSha256']=after_hash;doc['prefixUnchanged']=before is not None and before==after
   doc['changedPaths']=[] if before is None else [p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  except (Exception,SystemExit) as error:doc['prefixUnchanged']=False;doc['prefixCheckError']=str(error)
 doc['passed']=not doc.get('error') and doc['inputsUnchanged'] and doc['prefixUnchanged'] and doc.get('result',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')
 print(json.dumps({'passed':doc['passed'],'inputsUnchanged':doc['inputsUnchanged'],'prefixUnchanged':doc['prefixUnchanged'],'report':str(report)}))
 return 0 if doc['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
