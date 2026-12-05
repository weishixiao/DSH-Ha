#!/usr/bin/env python3
"""Real Context/Loader/HMR/disk-lock config edit acceptance, offline package peer.

No filesystem replacement, real pnpm, external network or runtime-prefix write.
Every arm uses one shared strict target-before overlay. Negative reverses the
complete fixed patch, restoring legal run scope and the actual old lock order.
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
ORIGINAL='config-editor-lock-order.diff'
BASENAME='config-editor-lock-order-alpha2.diff'
CANDIDATE_SHA='274ad5bbe1c8d5a4a867f148242a9753e33b8aad23761ad10456413686f6a3b0'
TARGET='node_modules/@deepseek-ai/dsh-config-editor/lib/index.js'
PROBE=HERE/'reviewed-config-lock-probe.mjs'
SCENARIOS=('install-save','ordinary-contention','no-hmr')
HOOK_TARGETS=(TARGET,*('node_modules/@deepseek-ai/'+n+'/lib/index.js' for n in ('dsh-plugin-manager','dsh-hmr','dsh-atomic-write','dsh-app-boot','cordis')))


def sha(data):return hashlib.sha256(data).hexdigest()


def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def inputs(node):
 paths={Path(__file__).resolve(),PROBE,node.resolve(),HERE/'list-patch-drift.py',HERE/'validate-reviewed-terminal.py',
        HERE/'validate-reviewed-phone-lifecycle.py',HERE/'port-map.txt',REPO/'runtime/lib/rtbuild.py',
        REPO/'runtime/patches/pins.json',REPO/'runtime/patches/series',HERE/BASENAME,
        REPO/'runtime/tests/fixtures/plugin-config-lock-order-probe.mjs'}
 paths.update((REPO/'runtime/patches').rglob('*.diff'));paths.update(HERE.rglob('*.diff'))
 files={str(p.resolve()):sha(p.read_bytes()) for p in sorted(paths)}
 return {'sha256':sha(json.dumps(files,sort_keys=True).encode()),'files':files}


def binding(before,after):
 return {'inputsBefore':before,'inputsAfter':after,'inputsUnchanged':before==after,
         'changedInputs':[p for p in sorted(before['files'].keys()|after['files'].keys()) if before['files'].get(p)!=after['files'].get(p)]}


def stage(chain,rt,reverse,prefix,ports):
 before={};rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=before)
 text=(HERE/BASENAME).read_text(encoding='utf-8');parsed=rt.parse_unified_diff(text)
 if len(parsed)!=1 or parsed[0][0]!=TARGET or len(parsed[0][1])!=2:raise ValueError('Expected exactly config-editor target / two complete hunks')
 if TARGET not in before:before[TARGET]=(prefix/TARGET).read_text(encoding='utf-8',errors='surrogateescape')
 for relative in HOOK_TARGETS:
  if relative not in before:before[relative]=(prefix/relative).read_text(encoding='utf-8',errors='surrogateescape')
 fixed=dict(before);fixed[TARGET]=rt.apply_hunks(before[TARGET],parsed[0][1],BASENAME)
 inverted=rt.parse_unified_diff(reverse(text));negative=dict(fixed)
 negative[TARGET]=rt.apply_hunks(fixed[TARGET],inverted[0][1],'complete old-order negative')
 if negative[TARGET]!=before[TARGET]:raise ValueError('Negative must restore exact old legal module')
 return {'baseline':before,'fixed':fixed,'negative':negative},rows


def script_for(prefix,overlay,scenario):
 modules={unquote((prefix/r).as_uri()).casefold():{'source':s,'format':'commonjs' if r.endswith('.cjs') else 'module'} for r,s in overlay.items() if r.endswith(('.js','.mjs','.cjs'))}
 return ("import {registerHooks} from 'node:module';\nconst modules="+json.dumps(modules,ensure_ascii=True)+';const moduleHookCounts={};\n'
  +"registerHooks({load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();if(Object.hasOwn(modules,key)){moduleHookCounts[key]=(moduleHookCounts[key]||0)+1;return {...modules[key],shortCircuit:true};}return next(url,ctx);}});\n"
  +"process.on('exit',()=>console.log('# REVIEWED_CONFIG_HOOK '+JSON.stringify(moduleHookCounts)));\n"
  +'process.env.SCENARIO='+json.dumps(scenario)+';\nawait import('+json.dumps(PROBE.as_uri())+');\n')


def parse_output(stdout):
 # Original probe prints the complete evidence JSON before business assertions.
 # Never accept partial JSON, a summary line or a synthetic success string.
 pos=stdout.find('{')
 if pos<0:raise ValueError('Missing real profile evidence')
 value,_=json.JSONDecoder().raw_decode(stdout[pos:])
 if not isinstance(value,dict):raise ValueError('Probe evidence must be object')
 hooks=re.findall(r'^# REVIEWED_CONFIG_HOOK (.+)$',stdout,re.M)
 if len(hooks)!=1:raise ValueError('Missing/duplicate hook record')
 return value,json.loads(hooks[0])


def event(value,name,request=None):
 matches=[r for r in value.get('events',[]) if r.get('event')==name and (request is None or r.get('request')==request)]
 if len(matches)!=1:raise ValueError('Missing/duplicate event: '+name)
 return matches[0]


def assess(run,prefix,scenario,arm):
 try:
  if run.get('error'):return False
  value=run['evidence'];counts=run['hookCounts']
  # HMR module is imported in all probes, including no-hmr control.
  if any(counts.get(unquote((prefix/r).as_uri()).casefold(),0)!=1 for r in HOOK_TARGETS):return False
  if value.get('scenario')!=scenario or value.get('sameProfile') is not True:return False
  if value.get('hmrPresent')!=(scenario!='no-hmr'):return False
  if value['installed']['application']!=('restart-required' if scenario=='no-hmr' else 'applied'):return False
  waiting=event(value,'profile-lock-retry');started=event(value,'request-start','save-B')
  applying=event(value,'install-applying');saved=event(value,'save-settled')
  if value.get('bTransitionsBeforeSave')!=0:return False
  bad_old=arm!='fixed' and scenario=='install-save'
  if bad_old:
   # The actual lock cycle must be observed; ReferenceError, generic timeout or
   # setup failure cannot satisfy this evidence-and-diagnostic conjunction.
   diagnostic=run.get('stderr','')
   package_return=event(value,'package-peer-return','install-A')
   install_hmr=event(value,'hmr-enter','install-A')
   install_done=event(value,'install-settled','install-A')
   save_hmr=event(value,'hmr-enter','save-B')
   return (run.get('exitCode')==1 and 'ERR_ASSERTION' in diagnostic and 'ReferenceError' not in diagnostic
     and ('package peer finished and installation reached HMR within the existing 2 s deadline' in diagnostic
          or 'save must not time out behind an install' in diagnostic)
     and waiting.get('hmrStore') is True and value.get('enteredAuthorizer') is False
     and value['saved'].get('ok') is False and 'timed out waiting for the writer lock' in value['saved'].get('error','')
     and value.get('finalCount')==0 and save_hmr['ms']<=waiting['ms']<=package_return['ms']<=applying['ms']
     and applying['ms']-started['ms']<1000 and install_hmr.get('hmrStore') is True
     and install_hmr['ms']-started['ms']>=2000
     and applying['ms']<install_hmr['ms']<=saved['ms']<=install_done['ms'])
  if run.get('exitCode')!=0 or run.get('stderr')!='':return False
  if '# REVIEWED_CONFIG_PROBE_COMPLETE '+scenario not in run.get('stdout',''):return False
  if scenario=='ordinary-contention':
   return (value['saved'].get('ok') is False and 'timed out waiting for the writer lock' in value['saved'].get('error','')
     and value.get('enteredAuthorizer') is False and value.get('finalCount')==0 and applying['ms']>saved['ms'])
  return (value['saved'].get('ok') is True and value.get('enteredAuthorizer') is True and value.get('finalCount')==1
    and value.get('persistedCount')==1 and waiting.get('hmrStore') is None and applying['ms']-started['ms']<1000)
 except (KeyError,ValueError,TypeError):return False


def execute(common,node,prefix,work,overlay,scenario,arm,timeout):
 temp=(work/(arm+'-'+scenario)).resolve()
 if temp.is_relative_to(prefix):raise ValueError('Private work resolves inside prefix')
 temp.mkdir(parents=True,exist_ok=True);argv=[str(node),'--expose-internals','--input-type=module','-']
 try:
  p=subprocess.run(argv,input=script_for(prefix,overlay,scenario),capture_output=True,encoding='utf-8',errors='replace',
                   env=common.clean_environment(prefix,temp),cwd=temp,timeout=timeout)
  result={'argv':argv,'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  try:result['evidence'],result['hookCounts']=parse_output(p.stdout)
  except (ValueError,json.JSONDecodeError) as error:result['error']=str(error)
 except subprocess.TimeoutExpired:result={'argv':argv,'exitCode':None,'error':'outer probe timeout; not regression evidence'}
 result['passed']=assess(result,prefix,scenario,arm);return result


def validate(common,node,prefix,work,timeout):
 chain=load(HERE/'list-patch-drift.py','config_chain');rt=chain.load_rtbuild(REPO)
 lifecycle=load(HERE/'validate-reviewed-phone-lifecycle.py','config_reverse')
 candidate=HERE/BASENAME
 if sha(candidate.read_bytes())!=CANDIDATE_SHA:raise ValueError('Frozen candidate hash changed')
 ports=chain.load_ports(HERE/'port-map.txt',REPO)
 if ORIGINAL in ports and ports[ORIGINAL].resolve()!=candidate.resolve():raise ValueError('Port map disagrees')
 arms,rows=stage(chain,rt,lifecycle.reverse_patch,prefix,ports);result={};syntax={}
 for arm,overlay in arms.items():
  syntax_run=subprocess.run([str(node),'--check','--input-type=module','-'],input=overlay[TARGET],capture_output=True,encoding='utf-8',errors='replace',env=common.clean_environment(prefix,work),cwd=work,timeout=timeout)
  syntax[arm]={'exitCode':syntax_run.returncode,'stderr':syntax_run.stderr}
  result[arm]={s:execute(common,node,prefix,work,overlay,s,arm,timeout) for s in SCENARIOS}
 counts={arm:{'scenarios':len(cases),'exit0':sum(r.get('exitCode')==0 for r in cases.values()),
              'exit1':sum(r.get('exitCode')==1 for r in cases.values()),'accepted':sum(r['passed'] for r in cases.values())} for arm,cases in result.items()}
 expected_counts={arm:{'scenarios':3,'exit0':3 if arm=='fixed' else 2,'exit1':0 if arm=='fixed' else 1,'accepted':3} for arm in arms}
 return {'candidateSha256':CANDIDATE_SHA,'predecessors':rows,'syntax':syntax,
  'scenarioCounts':counts,'expectedScenarioCounts':expected_counts,
  'overlaySha256':{a:{r:sha(s.encode('utf-8',errors='surrogateescape')) for r,s in sorted(ov.items())} for a,ov in arms.items()},
  'arms':result,'expectedScenariosPerArm':3,'passed':counts==expected_counts and all(r['exitCode']==0 for r in syntax.values()) and all(r['passed'] for cases in result.values() for r in cases.values())}


def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 for key in ('prefix','node','report','work-dir'):parser.add_argument('--'+key,type=absolute,required=True)
 parser.add_argument('--timeout',type=float,default=20);args=parser.parse_args(argv)
 prefix,node=args.prefix.resolve(strict=True),args.node.resolve(strict=True);report,work=args.report.resolve(),args.work_dir.resolve()
 if args.timeout<=0 or report.is_relative_to(prefix) or work.is_relative_to(prefix):parser.error('Positive timeout and external report/work-dir required')
 before_inputs=inputs(node);common=load(HERE/'validate-reviewed-terminal.py','config_common');before_hash,before=common.fingerprint(prefix)
 doc={'schema':1,'scope':'Real Context/Loader/HMR/profile disk lock with offline package peer; no filesystem replacement, pnpm/network/device proof',
      'prefix':str(prefix),'node':str(node),'prefixBeforeSha256':before_hash,'passed':False}
 try:
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha.2')
  work.mkdir(parents=True,exist_ok=True);doc['validation']=validate(common,node,prefix,work,args.timeout)
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  after_hash,after=common.fingerprint(prefix);doc['prefixAfterSha256']=after_hash;doc['prefixUnchanged']=before==after
  doc['changedPaths']=[p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  try:doc.update(binding(before_inputs,inputs(node)))
  except Exception as error:doc.update(inputsBefore=before_inputs,inputsUnchanged=False,inputSnapshotError=str(error))
 doc['passed']=not doc.get('error') and doc['prefixUnchanged'] and doc.get('inputsUnchanged',False) and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'prefixUnchanged':doc['prefixUnchanged'],'inputsUnchanged':doc.get('inputsUnchanged',False),'report':str(report)}));return 0 if doc['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
