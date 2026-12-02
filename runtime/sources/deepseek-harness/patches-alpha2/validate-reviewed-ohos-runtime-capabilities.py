#!/usr/bin/env python3
"""Finite actual JSONL -> registered capability GET route; not native capability execution."""
import argparse,hashlib,importlib.util,json,os,re,subprocess,sys
from pathlib import Path
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
FIXTURE=HERE/'reviewed-ohos-runtime-capabilities.test.mjs'
ROUTE=REPO/'runtime/ohos/capabilities/index.mjs'
TARGET='node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/index.js'
ORIGINAL='zzzzzzzzzzzz-ohos-runtime-capabilities.diff'
SHA='15b29d5a3138afe668648916caca138dbabeb5830b905aaf5ad7bde55e51e68f'
REQUIRED=['zzzzzzz-ohos-session-publication.diff','zzzzzzzz-ohos-atomic-publication.diff']
FAILED='actual JSONL openharmony marker via registered capability GET route'

def load():
 s=importlib.util.spec_from_file_location('caps_chain',HERE/'list-patch-drift.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def sha(p):
 d=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):d.update(b)
 return d.hexdigest()

def fingerprint(prefix):
 rows={p.relative_to(prefix).as_posix():sha(p)for p in sorted(prefix.rglob('*'))if p.is_file()};return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),rows

def inputs(node,candidate):
 c=load();paths={Path(__file__).resolve(),FIXTURE,node,candidate,HERE/'list-patch-drift.py',HERE/'port-map.txt',REPO/'runtime/lib/rtbuild.py',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json',REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json',REPO/'runtime/session-deletion/core.mjs'}
 paths.update((REPO/'runtime/patches').glob('*.diff'));paths.update(c.load_ports(HERE/'port-map.txt',REPO).values());paths.update((REPO/'runtime/ohos/capabilities').rglob('*.mjs'));paths.update((REPO/'runtime/ohos/publication').rglob('*.mjs'));paths.add(REPO/'runtime/ohos/node-version.json');return{str(p):sha(p)for p in sorted(paths)}

def environment(work):
 env={k:v for k,v in os.environ.items()if k.upper()in{'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','LANG','LC_ALL'}};env.update(TEMP=str(work),TMP=str(work),TMPDIR=str(work));return env

def module_format(prefix,rel):
 if rel.endswith('.cjs'):return'commonjs'
 if rel.endswith('.mjs'):return'module'
 p=(prefix/rel).parent
 while p.is_relative_to(prefix):
  if(p/'package.json').is_file():return'module'if json.loads((p/'package.json').read_text(encoding='utf-8')).get('type')=='module'else'commonjs'
  if p==prefix:break
  p=p.parent
 return'commonjs'

def require_predecessors(rows):
 for name in REQUIRED:
  matching=[row for row in rows if row['patch']==name]
  if len(matching)!=1 or matching[0]['status']!='applies':raise ValueError('Required complete publication predecessor not applied: '+name)

def counts(output):
 result={}
 for key in['tests','pass','fail','cancelled','skipped','todo']:
  found=re.findall(r'^# '+key+r' (\d+)\s*$',output,re.M)
  if len(found)!=1:raise ValueError('Missing/duplicate TAP '+key)
  result[key]=int(found[0])
 return result

def accepted(run,inverse=False):
 n=int(inverse)
 return(not run.get('error')and run.get('exitCode')==n and run.get('jsonlHookHits')==1 and run.get('routeHookHits')==1 and run.get('counts')=={'tests':2,'pass':2-n,'fail':n,'cancelled':0,'skipped':0,'todo':0}and run.get('failedTests')==([FAILED]if inverse else[]))

def undo(source,hunks):
 for old,new in reversed(hunks):
  if source.count(new)!=1:raise ValueError('Inverse hunk must match exactly once')
  source=source.replace(new,old,1)
 return source

def script_for(prefix,overlay,work):
 modules={unquote((prefix/r).as_uri()).casefold():{'format':module_format(prefix,r),'source':text}for r,text in overlay.items()if r.endswith(('.js','.mjs','.cjs'))}
 companion=(prefix/'node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/dsh-go-deletion.mjs').as_uri();modules[unquote(companion).casefold()]={'format':'module','source':(REPO/'runtime/session-deletion/core.mjs').read_text(encoding='utf-8')}
 route=unquote(ROUTE.as_uri()).casefold();target=unquote((prefix/TARGET).as_uri()).casefold()
 return("import{registerHooks}from'node:module';const m="+json.dumps(modules)+";const target="+json.dumps(target)+";const route="+json.dumps(route)+";let jsonlHookHits=0,routeHookHits=0;const loaded=[];registerHooks({resolve(s,c,n){if(s.endsWith('/dsh-go-deletion.mjs'))return{url:"+json.dumps(companion)+",shortCircuit:true};return n(s,c)},load(u,c,n){const k=decodeURIComponent(u).toLowerCase();if(k===route)routeHookHits++;if(m[k]){loaded.push(k);if(k===target)jsonlHookHits++;return{...m[k],shortCircuit:true}}return n(u,c)}});"
 +'process.env.CAPS_PREFIX='+json.dumps(str(prefix))+';process.env.CAPS_WORK='+json.dumps(str(work))+';process.env.REVIEWED_CAPS_ROUTE_URL='+json.dumps(ROUTE.as_uri())+';await import('+json.dumps(FIXTURE.as_uri())+');'
 +"process.on('exit',()=>{console.log('# REVIEWED_CAPS_HOOK '+JSON.stringify({jsonlHookHits,routeHookHits,loadedOverlayUrls:loaded}));if(jsonlHookHits!==1||routeHookHits!==1)process.exitCode=1});")

def execute(node,source,work,timeout):
 argv=[str(node),'--test-reporter=tap','--input-type=module','-']
 try:
  p=subprocess.run(argv,input=source,capture_output=True,encoding='utf-8',errors='replace',cwd=work,env=environment(work),timeout=timeout);row={'argv':argv,'scriptSha256':hashlib.sha256(source.encode()).hexdigest(),'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  try:
   row['counts']=counts(p.stdout);found=re.findall(r'^# REVIEWED_CAPS_HOOK (.+)$',p.stdout,re.M)
   if len(found)!=1:raise ValueError('Missing/duplicate runtime capability hook evidence')
   row.update(json.loads(found[0]));row['failedTests']=re.findall(r'^not ok \d+ - (.+)$',p.stdout,re.M)
  except ValueError as e:row['error']=str(e)
  return row
 except subprocess.TimeoutExpired:return{'argv':argv,'exitCode':None,'error':'timeout'}

def validate(prefix,node,work,timeout,candidate):
 if sha(candidate)!=SHA:raise ValueError('Frozen complete capability candidate changed')
 c=load();rt=c.load_rtbuild(REPO);ports=c.load_ports(HERE/'port-map.txt',REPO);before={};rows=c.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=before);require_predecessors(rows)
 parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
 if len(parsed)!=1 or parsed[0][0]!=TARGET or len(parsed[0][1])!=1:raise ValueError('Exact one-target one-hunk capability manifest required')
 raw=before.get(TARGET)
 if raw is None:raw=(prefix/TARGET).read_text(encoding='utf-8')
 fixed=rt.apply_hunks(raw,parsed[0][1],candidate.name);restored=undo(fixed,parsed[0][1])
 if restored!=raw:raise ValueError('Inverse differs from same-stage baseline')
 overlay=dict(before);overlay[TARGET]=fixed;inverse=dict(overlay);inverse[TARGET]=restored
 good=execute(node,script_for(prefix,overlay,work),work,timeout);bad=execute(node,script_for(prefix,inverse,work),work,timeout)
 return{'candidateSha256':sha(candidate),'manifest':{'target':TARGET,'hunks':1,'beforeSha256':hashlib.sha256(raw.encode()).hexdigest(),'fixedSha256':hashlib.sha256(fixed.encode()).hexdigest()},'predecessors':rows,'requiredPredecessors':REQUIRED,'routeSourceSha256':sha(ROUTE),'fixed':good,'inverse':bad,'inverseExactMatches':1,'inverseEqualsBaseline':True,'scope':'actual JSONL service + actual Cordis capabilities.apply registration + GET handler; webServer/connection transport seams, not real network or OH native execution','pending':['native publication capability execution','real HAP/device runtime'],'passed':accepted(good)and accepted(bad,True)}

def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for key in['prefix','node','report','work-dir','candidate']:p.add_argument('--'+key,type=absolute,required=True)
 p.add_argument('--timeout',type=float,default=60);a=p.parse_args(argv);prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);work,report=a.work_dir.resolve(),a.report.resolve();candidate=a.candidate.resolve(strict=True)
 if a.timeout<=0 or work.exists()or work.is_relative_to(prefix)or report.is_relative_to(prefix):p.error('Fresh work and outputs outside prefix required')
 doc={'schema':1,'passed':False,'prefix':str(prefix),'scope':'finite runtime-capability marker and route declaration contract'};h,before=fingerprint(prefix);doc['prefixBeforeSha256']=h;ib=None
 try:
  ib=inputs(node,candidate);doc['inputsBeforeSha256']=ib;v=subprocess.run([str(node),'--version'],capture_output=True,text=True,env=environment(work),timeout=10);doc['actualNodeVersion']=v.stdout.strip()
  if v.returncode or v.stdout.strip()!='v24.22.3':raise ValueError('Exact Node24.22.3 required')
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text())['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha2 input')
  work.mkdir(parents=True);doc['validation']=validate(prefix,node,work,a.timeout,candidate)
 except(Exception,SystemExit)as e:doc['error']=str(e)
 finally:
  h,after=fingerprint(prefix);doc.update(prefixAfterSha256=h,prefixUnchanged=before==after,changedPaths=[r for r in sorted(before.keys()|after.keys())if before.get(r)!=after.get(r)])
  try:ia=inputs(node,candidate);doc.update(inputsAfterSha256=ia,inputsUnchanged=ib is not None and ib==ia)
  except(Exception,SystemExit)as e:doc.update(inputsUnchanged=False,inputHashError=str(e))
 doc['passed']=not doc.get('error')and doc['prefixUnchanged']and doc['inputsUnchanged']and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'report':str(report)}));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
