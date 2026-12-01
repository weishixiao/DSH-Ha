#!/usr/bin/env python3
"""OH MCP refusal/router finite public API gate; prefix remains read-only.

Formal router arms use natural stop_before(router), excluding later start-close.
A separate integration snapshot walks naturally to start-close, then applies it.
SDK peers control only process/streams; no actual OH Worker/native/device claim.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
MCP='node_modules/@deepseek-ai/dsh-mcp-client/lib/index.js'
SDK={f:'node_modules/@modelcontextprotocol/client/dist/stdio.'+('cjs' if f=='cjs' else 'mjs') for f in ('esm','cjs')}
MANIFEST={
 'unavailable':('ohos-mcp-stdio-unavailable.diff','ohos-mcp-stdio-unavailable-alpha2.diff','39a81ae7372c0adf57113a81aa0ed2f37ce9ceb19edf8cbde394586d243685ff'),
 'router':('ohos-mcp-command-router.diff','ohos-mcp-command-router-alpha2.diff','00c7494a91735459872e12a4e1a909a4c966de384356dfa9fc27a956db8b0cc1'),
}
START_CLOSE='ohos-mcp-start-close.diff'
START_CLOSE_CANDIDATE='ohos-mcp-start-close-alpha2.diff'
FIXTURES={'mcp':HERE/'reviewed-ohos-mcp-router.test.mjs','sdk':HERE/'reviewed-ohos-mcp-router-sdk.test.mjs',
          'start-close':HERE/'reviewed-ohos-mcp-start-close.test.mjs'}
REFUSAL='OH stdio fails before touching transport or plugin services with stable error'
ROUTED='OH public MCP plugin negotiates through pluginProcess spawn and publishes real peer tool'
SEND='SDK spawn override starts public transport and pending send waits for callback plus drain'
PROCESS_CLOSE='SDK process close rejects pending public send and removes listeners'
PUBLIC_CLOSE='SDK public close rejects pending send before transport cleanup'


def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def sha(raw):return hashlib.sha256(raw).hexdigest()


def input_snapshot(node):
 paths={Path(__file__).resolve(),node.resolve(),*FIXTURES.values(),REPO/'runtime/tests/fixtures/phone-caller-mcp.mjs',
 HERE/'list-patch-drift.py',HERE/'validate-reviewed-terminal.py',HERE/'validate-reviewed-tools-protocol.py',
 REPO/'runtime/lib/rtbuild.py',HERE/'port-map.txt',REPO/'runtime/patches/pins.json',REPO/'runtime/patches/series'}
 paths.update((REPO/'runtime/patches').rglob('*.diff'));paths.update(HERE.rglob('*.diff'))
 paths.update(HERE/candidate for _,candidate,_ in MANIFEST.values());paths.add(HERE/START_CLOSE_CANDIDATE)
 files={str(p.resolve()):sha(p.read_bytes()) for p in sorted(paths)}
 return {'files':files,'sha256':sha(json.dumps(files,sort_keys=True).encode())}


def bind_inputs(before,after):
 return {'inputsBefore':before,'inputsAfter':after,'inputsUnchanged':before==after,
 'changedInputs':[p for p in sorted(before['files'].keys()|after['files'].keys()) if before['files'].get(p)!=after['files'].get(p)]}


def explicit_ports(chain):
 ports=chain.load_ports(HERE/'port-map.txt',REPO)
 for key,(original,basename,digest) in MANIFEST.items():
  path=(HERE/basename).resolve(strict=True)
  if sha(path.read_bytes())!=digest:raise ValueError('Frozen candidate changed: '+key)
  if original in ports and ports[original].resolve()!=path:raise ValueError('Map disagrees: '+original)
  ports[original]=path
 # Do not silently guess the later startup patch: it must already be registered.
 if ports.get(START_CLOSE)!=(HERE/START_CLOSE_CANDIDATE).resolve(strict=True):raise ValueError('Reviewed start-close must be explicitly registered')
 return ports


def apply_candidate(rt,prefix,overlay,path,expected):
 parsed=rt.parse_unified_diff(path.read_text(encoding='utf-8'));targets=[r for r,_ in parsed]
 if len(targets)!=len(set(targets)) or set(targets)!=set(expected) or any(not h for _,h in parsed):raise ValueError('Incomplete/repeated candidate target manifest: '+path.name)
 before=dict(overlay);fixed=dict(overlay)
 for r,h in parsed:
  if r not in before:before[r]=(prefix/r).read_text(encoding='utf-8',errors='surrogateescape')
  fixed[r]=rt.apply_hunks(before[r],h,path.name)
 return before,fixed


def mutate(overlay,kind,fmt=None):
 out=dict(overlay)
 if kind=='unavailable-negative':
  targets=[MCP];old='process.platform === "openharmony" && config.transport === "stdio"';new='false && config.transport === "stdio"'
 elif kind=='router-negative':
  targets=[MCP];old='spawn: process.platform === "openharmony" ? ctx.subprocess.pluginProcess.spawn : void 0';new='spawn: void 0'
 else:
  targets=[SDK[fmt]]
  old,new={
   'callback-negative':('if (written && drained) finish();','if (drained) finish();'),
   'drain-negative':('if (written && drained) finish();','if (written) finish();'),
   'close-negative':('for (const finish of this._pendingSends) finish(error);','for (const finish of this._pendingSends) void finish;'),
  }[kind]
 for r in targets:
  if out[r].count(old)!=1:raise ValueError('Negative mutation must match exactly once: '+kind+' '+r)
  out[r]=out[r].replace(old,new,1)
 return out


def stage(chain,rt,prefix,ports,case):
 stop=START_CLOSE if case=='integration' else MANIFEST[case][0]
 overlay={};rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=stop,overlay_out=overlay)
 path=ports[stop];expected=set(SDK.values()) if case=='integration' else {MCP} if case=='unavailable' else {MCP,*SDK.values()}
 baseline,fixed=apply_candidate(rt,prefix,overlay,path,expected)
 if case=='integration':
  if not any(r['patch']==MANIFEST['router'][0] and r['status']=='applies' for r in rows):raise ValueError('Natural integration did not apply router predecessor')
  return {'fixed':fixed},rows
 return {'baseline':baseline,'fixed':fixed,'negative':mutate(fixed,case+'-negative')},rows


def required_hooks(case,fixture,fmt):
 if fixture in ('sdk','start-close'):return [SDK[fmt]]
 # Managed client always uses the ESM SDK. CJS is independently loaded in its
 # own SDK run; never claim a CJS execution from ESM plugin activation.
 return [MCP,SDK['esm']]


def script_for(prefix,overlay,case,fixture,fmt):
 modules={unquote((prefix/r).as_uri()).casefold():{'source':s,'format':'commonjs' if r.endswith('.cjs') else 'module'} for r,s in overlay.items() if r.endswith(('.js','.mjs','.cjs'))}
 peer=(REPO/'runtime/tests/fixtures/phone-caller-mcp.mjs').resolve(strict=True)
 return ("import {registerHooks} from 'node:module';\nconst modules="+json.dumps(modules,ensure_ascii=True)+';const moduleHookCounts={};\n'
 +"registerHooks({load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();if(Object.hasOwn(modules,key)){moduleHookCounts[key]=(moduleHookCounts[key]||0)+1;return {...modules[key],shortCircuit:true};}return next(url,ctx);}});\n"
 +"process.on('exit',()=>console.log('# REVIEWED_OH_MCP_HOOK '+JSON.stringify(moduleHookCounts)));\n"
 +'process.env.REVIEWED_OH_MCP_CASE='+json.dumps('router' if case=='integration' else case)+';\n'
 +'process.env.REVIEWED_OH_MCP_FORMAT='+json.dumps(fmt)+';\n'
 +'process.env.REVIEWED_OH_MCP_PEER='+json.dumps(peer.as_uri())+';\n'
 +'process.env.REVIEWED_OHOS_MODULE='+json.dumps((prefix/SDK[fmt]).as_uri())+';\n'
 +'await import('+json.dumps(FIXTURES[fixture].as_uri())+');\n')


def expected_failures(case,fixture,arm):
 if fixture=='mcp':
  if arm=='fixed':return set()
  return {REFUSAL if case=='unavailable' else ROUTED}
 return {SEND} if arm in ('callback-negative','drain-negative') else {PROCESS_CLOSE,PUBLIC_CLOSE} if arm=='close-negative' else set()


def diagnostic_ok(name,row,case,arm):
 text=row.get('diagnostic','');code=row.get('code')
 if name==REFUSAL:return code=='ERR_ASSERTION' and 'service touched' in text
 if name==ROUTED:
  return (code=='ERR_OHOS_NO_SPAWN' and 'ERR_OHOS_NO_SPAWN' in text) if arm=='baseline' else (code=='ERR_ASSERTION' and 'real startup must use pluginProcess spawn' in text)
 if code!='ERR_ASSERTION':return False
 if name==SEND:return ('send must wait after drain alone' if arm=='callback-negative' else 'send must wait after callback alone') in text
 if name==PROCESS_CLOSE:return 'process close must reject pending send' in text
 if name==PUBLIC_CLOSE:return 'public close must reject pending send' in text
 return False


def accepted(run,case,fixture,arm):
 names=expected_failures(case,fixture,arm);total=3 if fixture=='sdk' else 2
 failed=run.get('failures',{})
 return (not run.get('error') and run.get('exitCode')==(1 if names else 0)
  and run.get('counts')=={'tests':total,'pass':total-len(names),'fail':len(names),'skipped':0,'cancelled':0,'todo':0}
  and run.get('targetHooksPassed') is True and set(failed)==names
  and all(diagnostic_ok(n,row,case,arm) for n,row in failed.items()))


def execute(common,protocol,node,prefix,work,overlay,case,fixture,fmt,arm,timeout):
 label='-'.join((case,fixture,fmt,arm));temp=(work/label).resolve()
 if temp.is_relative_to(prefix):raise ValueError('Private work resolves inside input prefix')
 temp.mkdir(parents=True,exist_ok=True)
 # Pin each required unmodified module in the in-memory manifest too, so hook
 # evidence covers actual source even when an original contributes no overlay.
 loaded=dict(overlay)
 for r in required_hooks(case,fixture,fmt):
  if r not in loaded:loaded[r]=(prefix/r).read_text(encoding='utf-8',errors='surrogateescape')
 argv=[str(node),'--test-reporter=tap','--input-type=module','-']
 import subprocess
 try:
  p=subprocess.run(argv,input=script_for(prefix,loaded,case,fixture,fmt),capture_output=True,encoding='utf-8',errors='replace',
                   cwd=temp,env=common.clean_environment(prefix,temp),timeout=timeout)
  result={'argv':argv,'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  try:
   result['counts']=common.tap_counts(p.stdout);result['failures']=protocol.failures(p.stdout)
   records=re.findall(r'^# REVIEWED_OH_MCP_HOOK (.+)$',p.stdout,re.M)
   if len(records)!=1:raise ValueError('Missing/duplicate per-target hook record')
   hits=json.loads(records[0]);result['moduleHookCounts']=hits
   checks={r:{'expected':1,'actual':hits.get(unquote((prefix/r).as_uri()).casefold(),0)} for r in required_hooks(case,fixture,fmt)}
   result['targetHooks']=checks;result['targetHooksPassed']=all(v['actual']==1 for v in checks.values())
  except (ValueError,KeyError) as error:result['error']=str(error)
 except subprocess.TimeoutExpired:result={'argv':argv,'exitCode':None,'error':'outer test timeout, not accepted negative evidence'}
 result['overlaySha256']={r:sha(s.encode('utf-8',errors='surrogateescape')) for r,s in sorted(loaded.items())}
 result['passed']=accepted(result,case,fixture,arm);return result


def validate(common,protocol,prefix,node,work,timeout,selected):
 chain=load(HERE/'list-patch-drift.py','oh_mcp_chain');rt=chain.load_rtbuild(REPO);ports=explicit_ports(chain);cases={}
 for case in selected:
  arms,rows=stage(chain,rt,prefix,ports,case);runs={}
  for arm,overlay in arms.items():runs['mcp-'+arm]=execute(common,protocol,node,prefix,work,overlay,case,'mcp','esm',arm,timeout)
  if case in ('router','integration'):
   for fmt in SDK:
    fixed=arms['fixed'];runs['sdk-'+fmt+'-fixed']=execute(common,protocol,node,prefix,work,fixed,case,'sdk',fmt,'fixed',timeout)
    if case=='router':
     for arm in ('callback-negative','drain-negative','close-negative'):
      runs['sdk-'+fmt+'-'+arm]=execute(common,protocol,node,prefix,work,mutate(fixed,arm,fmt),case,'sdk',fmt,arm,timeout)
    else:
     runs['start-close-'+fmt]=execute(common,protocol,node,prefix,work,fixed,case,'start-close',fmt,'fixed',timeout)
  cases[case]={'formalOrder':'natural router snapshot excludes later start-close' if case=='router' else 'natural router then start-close, separate integration' if case=='integration' else 'natural stdio-unavailable snapshot',
               'predecessors':rows,'runs':runs,'passed':all(r['passed'] for r in runs.values())}
 return {'cases':cases,'candidates':{k:{'original':o,'basename':b,'sha256':d} for k,(o,b,d) in MANIFEST.items()},
         'passed':all(c['passed'] for c in cases.values())}


def final_pass(doc):return not doc.get('error') and doc.get('inputsUnchanged') is True and doc.get('prefixUnchanged') is True and doc.get('validation',{}).get('passed',False)


def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ('prefix','node','report','work-dir'):parser.add_argument('--'+name,type=absolute,required=True)
 parser.add_argument('--case',choices=['all','unavailable','router','integration'],default='all');parser.add_argument('--timeout',type=float,default=60)
 args=parser.parse_args(argv);prefix,node=args.prefix.resolve(strict=True),args.node.resolve(strict=True);report,work=args.report.resolve(),args.work_dir.resolve()
 if args.timeout<=0 or work.is_relative_to(prefix) or report.is_relative_to(prefix):parser.error('Positive timeout and external work/report required')
 before_inputs=input_snapshot(node);common=load(HERE/'validate-reviewed-terminal.py','oh_mcp_common');protocol=load(HERE/'validate-reviewed-tools-protocol.py','oh_mcp_protocol')
 before_hash,before=common.fingerprint(prefix);doc={'schema':1,'scope':'Finite real MCP Context + synthetic stdio and actual SDK ESM/CJS APIs with controlled stream peers; no OH native/device proof',
  'prefix':str(prefix),'node':str(node),'prefixBeforeSha256':before_hash,'passed':False}
 try:
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha.2')
  work.mkdir(parents=True,exist_ok=True);selected=['unavailable','router','integration'] if args.case=='all' else [args.case];doc['selectedCases']=selected
  doc['validation']=validate(common,protocol,prefix,node,work,args.timeout,selected)
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  after_hash,after=common.fingerprint(prefix);doc['prefixAfterSha256']=after_hash;doc['prefixUnchanged']=before==after
  doc['changedPaths']=[p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  try:doc.update(bind_inputs(before_inputs,input_snapshot(node)))
  except Exception as error:doc.update(inputsBefore=before_inputs,inputsUnchanged=False,inputSnapshotError=str(error))
 doc['passed']=final_pass(doc);report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')
 print(json.dumps({'passed':doc['passed'],'prefixUnchanged':doc['prefixUnchanged'],'inputsUnchanged':doc.get('inputsUnchanged',False),'report':str(report)}));return 0 if doc['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
