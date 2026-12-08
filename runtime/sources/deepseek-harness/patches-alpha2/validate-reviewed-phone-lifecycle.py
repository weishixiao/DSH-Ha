#!/usr/bin/env python3
"""Real synthetic-stdio lifecycle acceptance; no device/phone/native-task claim.

Base+schema is one atomic ACK unit: the historical base has a known invalid SDK
schema reference. Retry and live-retry use independent strict predecessor states.
Only external report/work paths are written; all runtime modules load in memory.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
TARGET='node_modules/@deepseek-ai/dsh-mcp-client/lib/index.js'
FIXTURE=HERE/'reviewed-phone-lifecycle.test.mjs'
PATCHES={
 'base':('zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-phone-run-end.diff','phone-run-end-alpha2.diff','e3c114db0e049a9be687740672896cbabda7cdb80cc37c4e9486ce57ab07e238'),
 'schema':('zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-phone-run-end-schema.diff','phone-run-end-schema-alpha2.diff','ac172f5ed13651d2546c1774a426a6a72cf2036e62769a0f0d2e8202ce296bff'),
 'retry':('zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-phone-run-end-retry.diff','phone-run-end-retry-alpha2.diff','00737126f4220f1e02b1d9d1950d6debf57485b1be833c496240e22a15e36282'),
 'live':('zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-phone-run-end-live-retry.diff','phone-run-end-live-retry-alpha2.diff','4d4c0d7b57c23833c512db18b9fd01014349d68e0b2c0e936bf36cce846303a8'),
}
ACK='actual session end reaches managed MCP as a private ACK request with captured identity'
REPLACEMENT='an end whose calls used a retired connection reaches the replacement connection'
RETAINED='an end lost before its ACK is kept and delivered once on the next connection'
DROPPED='a dropped end is retried on the same live connection without another owned call'
DISPOSE='disposing a plugin cancels its pending same-connection end retry'
EXPECTED={
 'atomic':{'tests':1,'baseline':{ACK},'negative':{ACK}},
 'retry':{'tests':3,'baseline':{REPLACEMENT,RETAINED},'negative':{RETAINED}},
 'live':{'tests':2,'baseline':{DROPPED,DISPOSE},'negative':{DROPPED,DISPOSE}},
 'full':{'tests':13,'baseline':set(),'negative':set()},
}


def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def reverse_patch(text):
 """Reverse unified diff mechanically, preserving a unique header per target."""
 lines=[]
 for line in text.splitlines(keepends=True):
  if line.startswith('--- a/'):line='+++ b/'+line[6:]
  elif line.startswith('+++ b/'):line='--- a/'+line[6:]
  elif line.startswith('@@ '):
   match=re.match(r'@@ -(\d+(?:,\d+)?) \+(\d+(?:,\d+)?) @@(.*)',line.rstrip('\n'))
   if not match:raise ValueError('Unsupported hunk header')
   line='@@ -'+match[2]+' +'+match[1]+' @@'+match[3]+'\n'
  elif line.startswith('+'):line='-'+line[1:]
  elif line.startswith('-'):line='+'+line[1:]
  lines.append(line)
 # Unified parsers require old/new file headers in that order.
 for index in range(len(lines)-1):
  if lines[index].startswith('+++ b/') and lines[index+1].startswith('--- a/'):
   lines[index],lines[index+1]=lines[index+1],lines[index]
 return ''.join(lines)


def apply(rt,prefix,overlay,text,label):
 parsed=rt.parse_unified_diff(text);paths=[r for r,_ in parsed]
 if not paths or len(paths)!=len(set(paths)) or any(not h for _,h in parsed):raise ValueError('Empty/repeated candidate header: '+label)
 result=dict(overlay)
 for relative,hunks in parsed:
  raw=result.get(relative)
  if raw is None:raw=(prefix/relative).read_text(encoding='utf-8',errors='surrogateescape')
  result[relative]=rt.apply_hunks(raw,hunks,label)
 return result


def negative(overlay,stage):
 old,new={
  'atomic':('specTypeSchemas.EmptyResult,','specTypeSchemas.EmptyResultSchema,'),
  'retry':('run.sending = false;','run.sending = false; phoneRuns.delete(key);'),
  'live':('else schedulePhoneEndRetry();',''),
 }[stage]
 if overlay[TARGET].count(old)!=1:raise ValueError('Negative mutation must match exactly once: '+stage)
 result=dict(overlay);result[TARGET]=result[TARGET].replace(old,new,1);return result


def stage(chain,rt,prefix,ports,selected):
 key='schema' if selected=='atomic' else 'live' if selected=='full' else selected
 original,basename,_=PATCHES[key]
 predecessor={}
 rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=original,overlay_out=predecessor)
 text=(HERE/basename).read_text(encoding='utf-8')
 fixed=apply(rt,prefix,predecessor,text,basename)
 if selected=='full':return {'fixed':fixed},rows
 baseline=dict(predecessor)
 if selected=='atomic':
  # Snapshot immediately before schema includes intervening keyword/intrinsic
  # patches. Reverse only base on this same snapshot, so both arms retain those
  # independent predecessors; never replay a later target into baseline.
  base=(HERE/PATCHES['base'][1]).read_text(encoding='utf-8')
  baseline=apply(rt,prefix,predecessor,reverse_patch(base),'atomic baseline reverse base')
 return {'baseline':baseline,'fixed':fixed,'negative':negative(fixed,selected)},rows


def script_for(prefix,overlay,selected):
 modules={unquote((prefix/r).as_uri()).casefold():{'source':s,'format':'commonjs' if r.endswith('.cjs') else 'module'} for r,s in overlay.items() if r.endswith(('.js','.mjs','.cjs'))}
 wanted=unquote((prefix/TARGET).as_uri()).casefold()
 peer=(REPO/'runtime/tests/fixtures/phone-caller-mcp.mjs').resolve(strict=True)
 return ("import {registerHooks} from 'node:module';\nconst modules="+json.dumps(modules,ensure_ascii=True)+';\n'
  +'const wanted='+json.dumps(wanted)+';let hits=0;const loaded=new Set();const moduleHookCounts={};\n'
  +"registerHooks({load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();if(Object.hasOwn(modules,key)){loaded.add(key);moduleHookCounts[key]=(moduleHookCounts[key]||0)+1;if(key===wanted)hits++;return {...modules[key],shortCircuit:true};}return next(url,ctx);}});\n"
  +"process.on('exit',()=>{console.log('# REVIEWED_TERMINAL_HOOK '+JSON.stringify({moduleHookHits:hits,moduleHookCounts,loadedOverlayUrls:[...loaded]}));if(hits!==1)process.exitCode=1;});\n"
  +'process.env.REVIEWED_LIFECYCLE_STAGE='+json.dumps(selected)+';\n'
  +'process.env.REVIEWED_PHONE_PEER='+json.dumps(peer.as_uri())+';\n'
  +'await import('+json.dumps(FIXTURE.as_uri())+');\n')


def expected_failure(name,row):
 text=row.get('diagnostic','')
 if row.get('code')!='ERR_ASSERTION':return False
 if name==ACK:return ('deepStrictEqual' in text and 'sessionId' in text) or 'runLifecycle' in text or 'undefined !== 1' in text
 if name==REPLACEMENT:return 'timed out waiting for the end on the replacement' in text
 if name==RETAINED:return 'timed out waiting for the retained end' in text
 if name==DROPPED:return 'stdio barrier did not observe the expected end state' in text
 if name==DISPOSE:return 'one plugin retry timer after actual SDK timeout' in text and '0 !== 1' in text
 return False


def accepted(run,selected,arm):
 names=set() if arm=='fixed' else EXPECTED[selected][arm];total=EXPECTED[selected]['tests']
 actual=run.get('protocolFailures',{})
 return (not run.get('protocolError') and run.get('exitCode')==(0 if arm=='fixed' else 1)
  and run.get('moduleHookHits')==1 and run.get('counts')=={'tests':total,'pass':total-len(names),'fail':len(names),'cancelled':0,'skipped':0,'todo':0}
  and set(actual)==names and all(expected_failure(n,row) for n,row in actual.items()))


def check_hooks(run,prefix):
 required=[TARGET,'node_modules/@deepseek-ai/dsh-tools/lib/pipeline.js']
 observed=run.get('moduleHookCounts',{})
 checks={r:{'url':unquote((prefix/r).as_uri()).casefold(),
            'expected':1,'actual':observed.get(unquote((prefix/r).as_uri()).casefold(),0)} for r in required}
 run['runtimeTargetHooks']=checks
 run['declarationTargets']={r:{'kind':'declaration','runtimeExecutionClaim':False} for r in (
  'node_modules/@deepseek-ai/dsh-tools/lib/types/events.d.ts',
  'node_modules/@deepseek-ai/dsh-mcp-client/lib/types/tools.d.ts')}
 run['targetHooksPassed']=all(row['actual']==row['expected'] for row in checks.values())
 return run['targetHooksPassed']


def validate(common,protocol,prefix,node,work,timeout,selected):
 chain=load(HERE/'list-patch-drift.py','reviewed_lifecycle_chain');rt=chain.load_rtbuild(REPO);ports=chain.load_ports(HERE/'port-map.txt',REPO)
 for original,basename,digest in PATCHES.values():
  path=(HERE/basename).resolve(strict=True)
  if common.sha(path.read_bytes())!=digest:raise ValueError('Frozen lifecycle candidate hash changed: '+basename)
  parsed=rt.parse_unified_diff(path.read_text(encoding='utf-8'))
  expected={TARGET,'node_modules/@deepseek-ai/dsh-tools/lib/types/events.d.ts','node_modules/@deepseek-ai/dsh-mcp-client/lib/types/tools.d.ts'} if basename==PATCHES['base'][1] else {TARGET}
  if {r for r,_ in parsed}!=expected or len(parsed)!=len(expected) or any(not h for _,h in parsed):raise ValueError('Unexpected lifecycle target manifest: '+basename)
  if original in ports and ports[original].resolve()!=path:raise ValueError('Port map disagrees: '+original)
  ports[original]=path
 results={}
 for case in selected:
  arms,rows=stage(chain,rt,prefix,ports,case);runs={}
  for arm,overlay in arms.items():
   run=protocol.execute(common,node,script_for(prefix,overlay,case),prefix,work,case+'-'+arm,timeout)
   run['overlaySha256']={r:common.sha(s.encode('utf-8',errors='surrogateescape')) for r,s in sorted(overlay.items())}
   check_hooks(run,prefix)
   run['passed']=accepted(run,case,arm) and run['targetHooksPassed'];runs[arm]=run
  results[case]={'predecessors':rows,'arms':runs,'passed':all(r['passed'] for r in runs.values())}
 return {'cases':results,'candidates':{k:{'original':o,'basename':b,'sha256':d} for k,(o,b,d) in PATCHES.items()},
  'fixtureSha256':common.sha(FIXTURE.read_bytes()),'peerSha256':common.sha((REPO/'runtime/tests/fixtures/phone-caller-mcp.mjs').read_bytes()),
  'runnerSha256':common.sha(Path(__file__).read_bytes()),'protocolHelperSha256':common.sha((HERE/'validate-reviewed-tools-protocol.py').read_bytes()),
  'commonHelperSha256':common.sha((HERE/'validate-reviewed-terminal.py').read_bytes()),'sharedWalkerSha256':common.sha((HERE/'list-patch-drift.py').read_bytes()),
  'portMapSha256':common.sha((HERE/'port-map.txt').read_bytes()),'passed':all(r['passed'] for r in results.values())}


def input_snapshot(node):
 """Bind both helper implementations and every possible ordered patch input."""
 import hashlib
 paths={Path(__file__).resolve(),node.resolve(),FIXTURE.resolve(),
        REPO/'runtime/tests/fixtures/phone-caller-mcp.mjs',
        HERE/'list-patch-drift.py',HERE/'validate-reviewed-terminal.py',
        HERE/'validate-reviewed-tools-protocol.py',HERE/'port-map.txt',
        REPO/'runtime/patches/pins.json',REPO/'runtime/patches/series',
        REPO/'runtime/lib/rtbuild.py'}
 paths.update((REPO/'runtime/patches').rglob('*.diff'))
 # All candidate diffs are bound, including mapped predecessors beyond the four
 # lifecycle candidates. Add/remove/rename also changes the path-keyed manifest.
 paths.update(HERE.rglob('*.diff'))
 paths.update(HERE/basename for _,basename,_ in PATCHES.values())
 files={str(p.resolve()):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}
 return {'sha256':hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest(),'files':files}


def bind_inputs(document,before,after):
 document['inputsBefore']=before;document['inputsAfter']=after
 document['inputsUnchanged']=before==after
 old,new=before['files'],after['files']
 document['changedInputs']=[p for p in sorted(old.keys()|new.keys()) if old.get(p)!=new.get(p)]
 return document['inputsUnchanged']


def final_pass(document):
 return (not document.get('error') and document.get('prefixUnchanged') is True
         and document.get('inputsUnchanged') is True and document.get('validation',{}).get('passed',False))


def absolute(value):
 path=Path(value)
 if not path.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return path


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ('prefix','node','report','work-dir'):parser.add_argument('--'+name,type=absolute,required=True)
 parser.add_argument('--stage',choices=['all','atomic','retry','live','full'],default='all');parser.add_argument('--timeout',type=float,default=90)
 args=parser.parse_args(argv);prefix,node=args.prefix.resolve(strict=True),args.node.resolve(strict=True);report,work=args.report.resolve(),args.work_dir.resolve()
 if args.timeout<=0 or report.is_relative_to(prefix) or work.is_relative_to(prefix):parser.error('Positive timeout and external report/work-dir required')
 inputs_before=input_snapshot(node)
 common=load(HERE/'validate-reviewed-terminal.py','lifecycle_common');protocol=load(HERE/'validate-reviewed-tools-protocol.py','lifecycle_protocol')
 before_hash,before=common.fingerprint(prefix);doc={'schema':1,'scope':'Real synthetic stdio session-end ACK/replay/retry/disposal; base+schema atomic, no native phone or device proof',
 'prefix':str(prefix),'node':str(node),'nodeSha256':common.sha(node.read_bytes()),'prefixBeforeSha256':before_hash,'passed':False}
 try:
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha.2')
  work.mkdir(parents=True,exist_ok=True);selected=['atomic','retry','live','full'] if args.stage=='all' else [args.stage];doc['selectedStages']=selected
  doc['validation']=validate(common,protocol,prefix,node,work,args.timeout,selected)
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  after_hash,after=common.fingerprint(prefix);doc['prefixAfterSha256']=after_hash;doc['prefixUnchanged']=before==after
  doc['changedPaths']=[p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  try:bind_inputs(doc,inputs_before,input_snapshot(node))
  except Exception as error:
   doc['inputsBefore']=inputs_before;doc['inputsUnchanged']=False;doc['inputSnapshotError']=str(error)
 doc['passed']=final_pass(doc)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'prefixUnchanged':doc['prefixUnchanged'],'report':str(report)}));return 0 if doc['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
