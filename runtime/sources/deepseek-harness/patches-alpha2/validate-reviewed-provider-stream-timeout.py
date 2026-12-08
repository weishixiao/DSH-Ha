#!/usr/bin/env python3
"""Strict finite two-SDK stream body timeout acceptance; no prefix writes.
Original nine direct-fault cases plus eight real loopback cases, same-layer inverse.
"""
import argparse, hashlib, importlib.util, json, os, re, subprocess, sys
from pathlib import Path
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
ORIGINAL='ohos-provider-stream-body-timeout.diff'
CANDIDATE='ohos-provider-stream-body-timeout-alpha2.diff'
PREDECESSOR='ohos-provider-body-timeout.diff'
DIRECT=REPO/'runtime/tests/ohos/provider-body-timeout.test.mjs'
LOOPBACK=HERE/'reviewed-provider-stream-timeout.test.mjs'
TARGETS=['node_modules/@earendil-works/pi-ai/dist/api/anthropic-messages.js','node_modules/@earendil-works/pi-ai/dist/api/openai-responses.js']
COMPLETIONS='node_modules/@earendil-works/pi-ai/dist/api/openai-completions.js'


def load():
 s=importlib.util.spec_from_file_location('provider_chain',HERE/'list-patch-drift.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def sha(path):
 d=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):d.update(b)
 return d.hexdigest()

def fingerprint(prefix):
 rows={p.relative_to(prefix).as_posix():sha(p) for p in sorted(prefix.rglob('*')) if p.is_file()}
 return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),rows

def inputs(node):
 c=load();paths={Path(__file__).resolve(),node,DIRECT,LOOPBACK,HERE/CANDIDATE,HERE/'list-patch-drift.py',HERE/'port-map.txt',REPO/'runtime/lib/rtbuild.py',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json',REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json',REPO/'runtime/ohos/net/dispatcher.mjs'}
 paths.update((REPO/'runtime/ohos/net').glob('*.mjs'));paths.update((REPO/'runtime/patches').glob('*.diff'));paths.update(c.load_ports(HERE/'port-map.txt',REPO).values())
 return {str(p):sha(p) for p in sorted(paths)}

def environment(work):
 allowed={'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','LANG','LC_ALL'}
 env={k:v for k,v in os.environ.items() if k.upper()in allowed}
 env.update(TEMP=str(work),TMP=str(work),TMPDIR=str(work));return env

def counts(output):
 result={}
 for k in ['tests','pass','fail','cancelled','skipped','todo']:
  matches=re.findall(r'^# '+k+r' (\d+)\s*$',output,re.M)
  if len(matches)!=1:raise ValueError('Missing/duplicate TAP count '+k)
  result[k]=int(matches[0])
 return result

def failure_names(suite):
 if suite=='direct':return ['openai-responses.js: a body timeout says so','anthropic-messages.js: a body timeout says so']
 return [sdk+' real loopback '+mode for sdk in ['openai-responses.js','anthropic-messages.js'] for mode in ['idle','late-body']]

def exchanges_valid(run):
 rows=run.get('exchanges',[])
 expected={(sdk,mode)for sdk in ['openai-responses.js','anthropic-messages.js']for mode in ['idle','reset','late-body','abort']}
 return len(rows)==8 and {(r.get('sdk'),r.get('mode'))for r in rows}==expected and all(r.get('requests')==1 and r.get('onResponses')==1 for r in rows)


def accepted(run,suite,fixed):
 total=9 if suite=='direct'else 8;fail=0 if fixed else (2 if suite=='direct'else 4)
 return (not run.get('error') and run.get('exitCode')==int(fail>0) and run.get('counts')=={'tests':total,'pass':total-fail,'fail':fail,'cancelled':0,'skipped':0,'todo':0}
  and run.get('targetHookHits')==[1,1] and (suite!='loopback'or exchanges_valid(run)) and run.get('failedTests')==([] if fixed else failure_names(suite)))

def inverse(source,hunks):
 for old,new in reversed(hunks):
  if source.count(new)!=1:raise ValueError('Inverse SDK hunk must match exactly once')
  source=source.replace(new,old,1)
 return source

def script_for(prefix,overlay,test):
 modules={unquote((prefix/r).as_uri()).casefold():{'format':'commonjs'if r.endswith('.cjs')else'module','source':s}for r,s in overlay.items()if r.endswith(('.js','.mjs','.cjs'))}
 targets=[unquote((prefix/r).as_uri()).casefold()for r in TARGETS]
 return ("import {registerHooks}from'node:module';const modules="+json.dumps(modules)+";const targets="+json.dumps(targets)+";const hits=[0,0];const loaded=[];registerHooks({load(u,c,next){const k=decodeURIComponent(u).toLowerCase();if(modules[k]){loaded.push(k);targets.forEach((v,i)=>{if(v===k)hits[i]++});return {...modules[k],shortCircuit:true}}return next(u,c)}});"
  +'process.env.DSH_TEST_PREFIX='+json.dumps(str(prefix))+';await import('+json.dumps(test.as_uri())+');'
  +"process.on('exit',()=>{console.log('# REVIEWED_PROVIDER_HOOK '+JSON.stringify({targetHookHits:hits,loadedOverlayUrls:loaded}));if(hits.some(n=>n!==1))process.exitCode=1});")

def execute(node,source,work,timeout,syntax=False):
 argv=[str(node),*(['--check']if syntax else['--test-reporter=tap']),'--input-type=module','-']
 try:
  p=subprocess.run(argv,input=source,capture_output=True,encoding='utf-8',errors='replace',cwd=work,env=environment(work),timeout=timeout)
  r={'argv':argv,'scriptSha256':hashlib.sha256(source.encode()).hexdigest(),'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  if not syntax:
   try:
    r['counts']=counts(p.stdout);records=re.findall(r'^# REVIEWED_PROVIDER_HOOK (.+)$',p.stdout,re.M)
    if len(records)!=1:raise ValueError('Missing/duplicate hook evidence')
    r.update(json.loads(records[0]));r['failedTests']=re.findall(r'^not ok \d+ - (.+)$',p.stdout,re.M)
    r['exchanges']=[json.loads(row)for row in re.findall(r'^(?:# )+REVIEWED_PROVIDER_EXCHANGE (.+)$',p.stdout,re.M)]
   except ValueError as e:r['error']=str(e)
  return r
 except subprocess.TimeoutExpired:return {'argv':argv,'exitCode':None,'error':'timeout'}

def validate(prefix,node,work,timeout):
 c=load();rt=c.load_rtbuild(REPO);ports=c.load_ports(HERE/'port-map.txt',REPO);candidate=(HERE/CANDIDATE).resolve(strict=True)
 if ORIGINAL in ports and ports[ORIGINAL]!=candidate:raise ValueError('Port map candidate disagreement')
 ports[ORIGINAL]=candidate
 before={};rows=c.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=before)
 predecessor=next((row for row in rows if row['patch']==PREDECESSOR),None)
 if not predecessor or predecessor['status']!='applies':raise ValueError('Completions predecessor must naturally apply; no guessed remapping')
 parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
 if len(parsed)!=2 or set(r for r,h in parsed)!=set(TARGETS)or any(len(h)!=1 for r,h in parsed):raise ValueError('Need both SDK targets, one complete hunk each')
 fixed=dict(before);manifest={}
 for rel,hunks in parsed:
  raw=before.get(rel)
  if raw is None:raw=(prefix/rel).read_text(encoding='utf-8',errors='surrogateescape');before[rel]=raw
  fixed[rel]=rt.apply_hunks(raw,hunks,candidate.name);manifest[rel]={'hunks':len(hunks),'beforeSha256':hashlib.sha256(raw.encode()).hexdigest(),'fixedSha256':hashlib.sha256(fixed[rel].encode()).hexdigest()}
 if 'withCauseDetail(error)'not in fixed[TARGETS[0]]:raise ValueError('Alpha2 Anthropic causal error formatting lost')
 negative=dict(fixed)
 for rel,hunks in parsed:
  negative[rel]=inverse(fixed[rel],hunks)
  if negative[rel]!=before[rel]:raise ValueError('Inverse differs from same-stage baseline')
 syntax={rel:execute(node,fixed[rel],work,timeout,True)for rel in TARGETS}
 arms={}
 for name,overlay in [('baseline',before),('fixed',fixed),('negative',negative)]:
  arms[name]={suite:execute(node,script_for(prefix,overlay,test),work,timeout)for suite,test in [('direct',DIRECT),('loopback',LOOPBACK)]}
 return {'candidateSha256':sha(candidate),'manifest':manifest,'predecessors':rows,'completionsPredecessor':predecessor,
  'inverse':{'matchesPerTarget':1,'equalsSameLayerBaseline':True},'syntax':syntax,'arms':arms,
  'overlaySha256':{r:hashlib.sha256(s.encode()).hexdigest()for r,s in fixed.items()},
  'passed':all(r['exitCode']==0 for r in syntax.values())and all(accepted(run,suite,name=='fixed')for name,suites in arms.items()for suite,run in suites.items())}

def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for name in ['prefix','node','report','work-dir']:p.add_argument('--'+name,type=absolute,required=True)
 p.add_argument('--timeout',type=float,default=60);a=p.parse_args(argv)
 prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);report,work=a.report.resolve(),a.work_dir.resolve()
 if a.timeout<=0 or report.is_relative_to(prefix)or work.is_relative_to(prefix):p.error('Positive timeout/outputs outside prefix required')
 doc={'schema':1,'prefix':str(prefix),'passed':False,'scope':'finite real SDK direct-error and loopback OH dispatcher body timeout/reset/caller-abort; no remote provider/device proof'}
 h,before=fingerprint(prefix);doc['prefixBeforeSha256']=h;ib=None
 try:
  ib=inputs(node);doc['inputsBeforeSha256']=ib
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text())['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha2 prefix')
  work.mkdir(parents=True,exist_ok=True);doc['validation']=validate(prefix,node,work,a.timeout)
 except(Exception,SystemExit)as e:doc['error']=str(e)
 finally:
  h,after=fingerprint(prefix);doc.update(prefixAfterSha256=h,prefixUnchanged=before==after,changedPaths=[r for r in sorted(before.keys()|after.keys())if before.get(r)!=after.get(r)])
  try:ia=inputs(node);doc.update(inputsAfterSha256=ia,inputsUnchanged=ib is not None and ib==ia)
  except(Exception,SystemExit)as e:doc.update(inputsUnchanged=False,inputHashError=str(e))
 doc['passed']=not doc.get('error')and doc['prefixUnchanged']and doc['inputsUnchanged']and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'report':str(report)}));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
