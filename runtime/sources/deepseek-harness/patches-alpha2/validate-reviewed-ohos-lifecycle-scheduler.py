#!/usr/bin/env python3
"""Finite lifecycle public scheduler3 evidence with exact five companion inputs.
No cold/native/Worker acceptance and no automatic lifecycle registration.
"""
import argparse,hashlib,importlib.util,json,os,re,subprocess,sys
from pathlib import Path
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
FIXTURE=HERE/'reviewed-ohos-lifecycle-scheduler.test.mjs'
ORIGINAL='zzzzzzzzzzzzz-ohos-lifecycle.diff'
CANDIDATE_SHA='18094d3bd631dcc583d390f64055fe994e9543aefcd952d8a533ca1c0bdf0551'
PIPELINE='node_modules/@deepseek-ai/dsh-tools/lib/pipeline.js'
TARGETS={'node_modules/@deepseek-ai/dsh-agent-loop/lib/index.js':4,'node_modules/@deepseek-ai/dsh-http-proxy/lib/index.js':2,'node_modules/@deepseek-ai/dsh-spill-policy/lib/index.js':1,'node_modules/@deepseek-ai/dsh-timeout/lib/index.js':2,'node_modules/@deepseek-ai/dsh-tool-fs-search/lib/index.js':1,PIPELINE:5}
STAGES=[('recall','companion-recall-gates.diff','29bdb1e3aba0728b4e2591f58b4173422f11ebd4d3b84a99bcd4ef265a001f9a'),('signals','companion-signals.diff','0bf1e7301bb65b9f4894ce9f4d7fb203fb367f4a4d939cdcfedf91030feb604d'),('phone','companion-phone-memory-request.diff','53401fc4eb7cb652859e70800390176679dae019686aa5af4664f20446e38e2e'),('aux','companion-auxiliary-single-request.diff','cea4497a8885640842467e0701948eabf1723285d9d8159f725d37c590c47521'),('chat','companion-chat-usage-receipts.diff','fd1cb8f96b19acdc37bffdf6e806d265f2fe502ab478df46e9ea5e24689e67ae')]
NEGATIVE_TOKEN='durableSessionData !== void 0 ? durableSessionData : {'
FAILED_TEST='actual public scheduler gates before tool-call and preserves durable outcome/source identity'

def load():
 s=importlib.util.spec_from_file_location('lifecycle_chain',HERE/'list-patch-drift.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def sha(p):
 d=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):d.update(b)
 return d.hexdigest()

def fingerprint(prefix):
 rows={p.relative_to(prefix).as_posix():sha(p)for p in sorted(prefix.rglob('*'))if p.is_file()};return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),rows

def inputs(node,candidate,explicit):
 c=load();paths={Path(__file__).resolve(),FIXTURE,node,candidate,HERE/'list-patch-drift.py',HERE/'port-map.txt',REPO/'runtime/lib/rtbuild.py',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json',REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json'}
 paths.update((REPO/'runtime/patches').glob('*.diff'));paths.update(c.load_ports(HERE/'port-map.txt',REPO).values());paths.update(explicit.values());return{str(p):sha(p)for p in sorted(paths)}

def environment(work):
 e={k:v for k,v in os.environ.items()if k.upper()in{'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','LANG','LC_ALL'}};e.update(TEMP=str(work),TMP=str(work),TMPDIR=str(work));return e

def module_format(prefix,rel):
 if rel.endswith('.cjs'):return'commonjs'
 if rel.endswith('.mjs'):return'module'
 p=(prefix/rel).parent
 while p.is_relative_to(prefix):
  if(p/'package.json').is_file():return'module'if json.loads((p/'package.json').read_text(encoding='utf-8')).get('type')=='module'else'commonjs'
  if p==prefix:break
  p=p.parent
 return'commonjs'

def counts(output):
 result={}
 for key in['tests','pass','fail','cancelled','skipped','todo']:
  hit=re.findall(r'^# '+key+r' (\d+)\s*$',output,re.M)
  if len(hit)!=1:raise ValueError('Missing/duplicate TAP '+key)
  result[key]=int(hit[0])
 return result

def accepted(run,negative=False):
 n=int(negative)
 return(not run.get('error')and run.get('exitCode')==n and run.get('pipelineHookHits')==1 and run.get('counts')=={'tests':3,'pass':3-n,'fail':n,'cancelled':0,'skipped':0,'todo':0}and run.get('failedTests')==([FAILED_TEST]if negative else[]))

def negative_source(source):
 if source.count(NEGATIVE_TOKEN)!=1:raise ValueError('Durable-data consumption token must match exactly once')
 return source.replace(NEGATIVE_TOKEN,'{',1)

def script_for(prefix,overlay):
 modules={unquote((prefix/r).as_uri()).casefold():{'format':module_format(prefix,r),'source':s}for r,s in overlay.items()if r.endswith(('.js','.mjs','.cjs'))}
 target=unquote((prefix/PIPELINE).as_uri()).casefold()
 return("import{registerHooks}from'node:module';const modules="+json.dumps(modules)+";const target="+json.dumps(target)+";let hits=0;const loaded=[];registerHooks({load(u,c,next){const k=decodeURIComponent(u).toLowerCase();if(modules[k]){loaded.push(k);if(k===target)hits++;return{...modules[k],shortCircuit:true}}return next(u,c)}});"
 +'process.env.LIFECYCLE_PIPELINE_URL='+json.dumps((prefix/PIPELINE).as_uri())+';await import('+json.dumps(FIXTURE.as_uri())+');'
 +"process.on('exit',()=>{console.log('# REVIEWED_LIFECYCLE_HOOK '+JSON.stringify({pipelineHookHits:hits,loadedOverlayUrls:loaded}));if(hits!==1)process.exitCode=1});")

def execute(node,source,work,timeout,syntax=False):
 argv=[str(node),*(['--check']if syntax else['--test-reporter=tap']),'--input-type=module','-']
 try:
  p=subprocess.run(argv,input=source,capture_output=True,encoding='utf-8',errors='replace',cwd=work,env=environment(work),timeout=timeout)
  r={'argv':argv,'scriptSha256':hashlib.sha256(source.encode()).hexdigest(),'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  if not syntax:
   try:
    r['counts']=counts(p.stdout);records=re.findall(r'^# REVIEWED_LIFECYCLE_HOOK (.+)$',p.stdout,re.M)
    if len(records)!=1:raise ValueError('Missing/duplicate pipeline hook evidence')
    r.update(json.loads(records[0]));r['failedTests']=re.findall(r'^not ok \d+ - (.+)$',p.stdout,re.M)
   except ValueError as e:r['error']=str(e)
  return r
 except subprocess.TimeoutExpired:return{'argv':argv,'exitCode':None,'error':'timeout'}

def stage_sources(prefix,candidate,explicit):
 if sha(candidate)!=CANDIDATE_SHA:raise ValueError('Frozen six-target lifecycle candidate changed')
 c=load();rt=c.load_rtbuild(REPO);ports=c.load_ports(HERE/'port-map.txt',REPO);order=rt.patch_names(str(REPO/'runtime/patches'));records=[];selected=[]
 for key,suffix,expected in STAGES:
  p=explicit[key]
  if sha(p)!=expected:raise ValueError('Explicit '+key+' source identity changed')
  names=[name for name in order if name.endswith(suffix)]
  if len(names)!=1:raise ValueError('Ambiguous natural stage '+key)
  ports[names[0]]=p;selected.append(names[0]);records.append({'stage':key,'original':names[0],'candidate':str(p),'sha256':expected})
 if[name for name in order if name in selected]!=selected:raise ValueError('Explicit five differ from natural order')
 overlay={};rows=c.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=overlay)
 if any(not any(r['patch']==name and r['status']=='applies'for r in rows)for name in selected):raise ValueError('Not all five explicit stages applied before lifecycle')
 parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
 if len(parsed)!=6 or{rel:len(hs)for rel,hs in parsed}!=TARGETS:raise ValueError('Complete six-target fifteen-hook manifest required')
 staged={};manifest={}
 for rel,hs in parsed:
  raw=overlay.get(rel)
  if raw is None:raw=(prefix/rel).read_text(encoding='utf-8')
  staged[rel]=rt.apply_hunks(raw,hs,candidate.name);manifest[rel]={'hunks':len(hs),'beforeSha256':hashlib.sha256(raw.encode()).hexdigest(),'fixedSha256':hashlib.sha256(staged[rel].encode()).hexdigest()}
 overlay.update(staged);return overlay,manifest,rows,records

def validate(prefix,node,work,timeout,candidate,explicit):
 overlay,manifest,rows,records=stage_sources(prefix,candidate,explicit);syntax={r:execute(node,overlay[r],work,timeout,True)for r in TARGETS}
 fixed=execute(node,script_for(prefix,overlay),work,timeout);bad=dict(overlay);bad[PIPELINE]=negative_source(overlay[PIPELINE]);negative=execute(node,script_for(prefix,bad),work,timeout)
 return{'candidateSha256':sha(candidate),'manifest':manifest,'explicitStages':records,'predecessors':rows,'syntax':syntax,'fixed':fixed,'negative':negative,'negativeEdit':{'target':PIPELINE,'matches':1,'change':'omit durableSessionData override only; all gate/recall/companion code remains'},'controlledBoundaries':['executor-owned pipeline implementation','lifecycle protocol owner: controlled gate/outcome callbacks','session append transport records actual call/result identity'],'pending':['actual AgentLoop preStep/cold resume execution','native publication/ownership/crash recovery','Worker platform/native lifecycle/device behavior'],'sourceVisibility':'all predecessor modules available through loader; only actual executed pipeline is required to hit once, other five targets are manifest+syntax only','passed':all(r['exitCode']==0 for r in syntax.values())and accepted(fixed)and accepted(negative,True)}

def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for key in['prefix','node','report','work-dir','candidate']+[key+'-candidate'for key,_,_ in STAGES]:p.add_argument('--'+key,type=absolute,required=True)
 p.add_argument('--timeout',type=float,default=60);a=p.parse_args(argv);prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);report,work=a.report.resolve(),a.work_dir.resolve();candidate=a.candidate.resolve(strict=True);explicit={key:getattr(a,key+'_candidate').resolve(strict=True)for key,_,_ in STAGES}
 if a.timeout<=0 or work.exists()or work.is_relative_to(prefix)or report.is_relative_to(prefix):p.error('Fresh work and outputs outside prefix required')
 doc={'schema':1,'prefix':str(prefix),'passed':False,'scope':'finite actual public lifecycle scheduler3 on exact five-source overlay; no whole lifecycle registration proof'};h,before=fingerprint(prefix);doc['prefixBeforeSha256']=h;ib=None
 try:
  ib=inputs(node,candidate,explicit);doc['inputsBeforeSha256']=ib;v=subprocess.run([str(node),'--version'],capture_output=True,text=True,env=environment(work),timeout=10);doc['actualNodeVersion']=v.stdout.strip()
  if v.returncode or v.stdout.strip()!='v24.22.3':raise ValueError('Exact official Node v24.22.3 required')
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text())['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha2 prefix')
  work.mkdir(parents=True);doc['validation']=validate(prefix,node,work,a.timeout,candidate,explicit)
 except(Exception,SystemExit)as e:doc['error']=str(e)
 finally:
  h,after=fingerprint(prefix);doc.update(prefixAfterSha256=h,prefixUnchanged=before==after,changedPaths=[r for r in sorted(before.keys()|after.keys())if before.get(r)!=after.get(r)])
  try:ia=inputs(node,candidate,explicit);doc.update(inputsAfterSha256=ia,inputsUnchanged=ib is not None and ib==ia)
  except(Exception,SystemExit)as e:doc.update(inputsUnchanged=False,inputHashError=str(e))
 doc['passed']=not doc.get('error')and doc['prefixUnchanged']and doc['inputsUnchanged']and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'report':str(report)}));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
