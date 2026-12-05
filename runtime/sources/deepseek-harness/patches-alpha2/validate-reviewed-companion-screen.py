#!/usr/bin/env python3
"""Atomic screen pair + after-screen Agent-model composition; finite real Facade/SDK2."""
import argparse,hashlib,importlib.util,json,os,re,subprocess,sys
from pathlib import Path
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
FIXTURE=HERE/'reviewed-companion-screen.test.mjs'
LLM='node_modules/@deepseek-ai/dsh-llm/lib/index.js'
DEEP='node_modules/@deepseek-ai/dsh-llm-deepseek/lib/index.js'
PI='node_modules/@deepseek-ai/dsh-llm-pi-ai/lib/index.js'
SDK='node_modules/@earendil-works/pi-ai/dist/api/openai-completions.js'
STAGES=[('screen1','companion-screen-image.diff','f569c403fd6d54c9e11755345e55cae447fcbc8834c902d934503b2ddfd9aa09',{LLM,DEEP}),('screen2','companion-screen-piai-image.diff','e3c67487a336c49d10a19016dda65c68b7330c1a98c9ff45b326c0e8e511b6f8',{LLM,PI}),('agent','companion-agent-model-call.diff','54cb905afc999f2085ca792186dc65a770015db87a2e2035365c1f172f60f15f',{LLM})]
FAILED='registered Facade Pi JPEG512 uses actual SDK text blocks and JPEG513 rejects before fetch; plain text unchanged'


def load():
 s=importlib.util.spec_from_file_location('screen_chain',HERE/'list-patch-drift.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def sha(p):
 d=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):d.update(b)
 return d.hexdigest()

def fingerprint(prefix):
 rows={p.relative_to(prefix).as_posix():sha(p)for p in sorted(prefix.rglob('*'))if p.is_file()};return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),rows

def inputs(node,candidates):
 c=load();paths={Path(__file__).resolve(),FIXTURE,node,HERE/'list-patch-drift.py',HERE/'port-map.txt',REPO/'runtime/lib/rtbuild.py',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json',REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json'}
 paths.update((REPO/'runtime/patches').glob('*.diff'));paths.update(c.load_ports(HERE/'port-map.txt',REPO).values());paths.update(candidates.values());return{str(p):sha(p)for p in sorted(paths)}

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

def stage_sources(prefix,candidates,agent_sha):
 if agent_sha!=STAGES[2][2]:raise ValueError('Explicit independently frozen after-screen Agent SHA required')
 c=load();rt=c.load_rtbuild(REPO);ports=c.load_ports(HERE/'port-map.txt',REPO);pins=json.loads((REPO/'runtime/patches/pins.json').read_text());natural,_=rt.select_dsh_patches(pins,str(REPO/'runtime/patches'),'ohos');names=[r[1]for r in STAGES]
 if[n for n in natural if n in names]!=names:raise ValueError('Stages differ from natural selected order')
 records=[]
 for key,original,expected,targets in STAGES:
  candidate=candidates[key];expected=agent_sha if key=='agent'else expected
  if sha(candidate)!=expected:raise ValueError('Frozen '+key+' candidate changed')
  parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
  if len(parsed)!=len(targets)or{r for r,_ in parsed}!=targets or any(not hs for _,hs in parsed):raise ValueError('Incomplete/repeated target manifest: '+key)
  ports[original]=candidate
 # Capture actual same-stage sources for each delta; no out-of-order cumulative override.
 for key,original,_,targets in STAGES:
  before={};rows=c.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=original,overlay_out=before);parsed=rt.parse_unified_diff(candidates[key].read_text(encoding='utf-8'));target_rows=[]
  for rel,hs in parsed:
   raw=before.get(rel)
   if raw is None:raw=(prefix/rel).read_text(encoding='utf-8')
   fixed=rt.apply_hunks(raw,hs,candidates[key].name);target_rows.append({'path':rel,'hunks':len(hs),'beforeSha256':hashlib.sha256(raw.encode()).hexdigest(),'fixedSha256':hashlib.sha256(fixed.encode()).hexdigest()})
  records.append({'key':key,'original':original,'candidate':str(candidates[key]),'sha256':sha(candidates[key]),'targets':target_rows})
 position=natural.index(names[-1]);next_selected=natural[position+1]if position+1<len(natural)else None;overlay={};rows=c.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=next_selected,overlay_out=overlay)
 for name in names:
  if not any(r['patch']==name and r['status']=='applies'for r in rows):raise ValueError('Atomic stage not applied: '+name)
 return overlay,records,rows,next_selected

def negative_source(source):
 tokens=[('image.width < 1 || image.width > 512 || image.height < 1 || image.height > 512','image.width < 1 || image.width > 513 || image.height < 1 || image.height > 513'),('image.width * image.height > budget.maxPixels ||','false ||')]
 for old,new in tokens:
  if source.count(old)!=1:raise ValueError('Exact Pi validation negative must match once')
  source=source.replace(old,new,1)
 return source

def script_for(prefix,overlay):
 modules={unquote((prefix/r).as_uri()).casefold():{'format':module_format(prefix,r),'source':s}for r,s in overlay.items()if r.endswith(('.js','.mjs','.cjs'))};wanted={key:unquote((prefix/rel).as_uri()).casefold()for key,rel in[('llm',LLM),('deep',DEEP),('pi',PI),('sdk',SDK)]}
 return("import{registerHooks}from'node:module';const modules="+json.dumps(modules)+";const wanted="+json.dumps(wanted)+";const hits={llm:0,deep:0,pi:0,sdk:0};const loaded=[];registerHooks({load(u,c,next){const k=decodeURIComponent(u).toLowerCase();for(const[name,url]of Object.entries(wanted))if(k===url)hits[name]++;if(modules[k]){loaded.push(k);return{...modules[k],shortCircuit:true}}return next(u,c)}});"
 +'process.env.SCREEN_PREFIX='+json.dumps(str(prefix))+';await import('+json.dumps(FIXTURE.as_uri())+');'
 +"process.on('exit',()=>{console.log('# REVIEWED_SCREEN_HOOK '+JSON.stringify({hits,loadedOverlayUrls:loaded}));if(Object.values(hits).some(n=>n!==1))process.exitCode=1});")

def counts(out):
 result={}
 for key in['tests','pass','fail','cancelled','skipped','todo']:
  hits=re.findall(r'^# '+key+r' (\d+)\s*$',out,re.M)
  if len(hits)!=1:raise ValueError('Missing/duplicate TAP '+key)
  result[key]=int(hits[0])
 return result

def accepted(run,negative=False):
 n=int(negative)
 return(not run.get('error')and run.get('exitCode')==n and run.get('hits')=={'llm':1,'deep':1,'pi':1,'sdk':1}and run.get('counts')=={'tests':2,'pass':2-n,'fail':n,'cancelled':0,'skipped':0,'todo':0}and run.get('failedTests')==([FAILED]if negative else[])and run.get('fetch')=={'deepFetch':1,'piFetch':2})

def execute(node,script,work,timeout):
 argv=[str(node),'--test-reporter=tap','--input-type=module','-']
 try:
  p=subprocess.run(argv,input=script,capture_output=True,encoding='utf-8',errors='replace',cwd=work,env=environment(work),timeout=timeout);row={'argv':argv,'scriptSha256':hashlib.sha256(script.encode()).hexdigest(),'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  try:
   row['counts']=counts(p.stdout);row['failedTests']=re.findall(r'^not ok \d+ - (.+)$',p.stdout,re.M)
   for marker in['HOOK','FETCH']:
    matches=re.findall(r'^(?:# )+REVIEWED_SCREEN_'+marker+r' (.+)$',p.stdout,re.M)
    if len(matches)!=1:raise ValueError('Missing/duplicate SCREEN '+marker)
    data=json.loads(matches[0])
    if marker=='HOOK':row.update(data)
    else:row['fetch']=data
  except ValueError as e:row['error']=str(e)
  return row
 except subprocess.TimeoutExpired:return{'argv':argv,'exitCode':None,'error':'timeout'}

def validate(prefix,node,work,timeout,candidates,agent_sha):
 overlay,stages,rows,next_selected=stage_sources(prefix,candidates,agent_sha);fixed=execute(node,script_for(prefix,overlay),work,timeout);bad=dict(overlay);bad[PI]=negative_source(overlay[PI]);negative=execute(node,script_for(prefix,bad),work,timeout)
 return{'stages':stages,'predecessors':rows,'stopBeforeDynamicNextSelected':next_selected,'targetHashes':{r:hashlib.sha256(overlay[r].encode()).hexdigest()for r in[LLM,DEEP,PI]},'fixed':fixed,'negative':negative,'negativeExactEdits':2,'scope':'actual registered LlmRuntime Facade + actual Deep adapter/Pi SDK with controlled HTTP SSE; synthetic JPEG SOF/parser, not capture/decode or native codec','pending':['screen capture/device transport','codec success/HAP capability'],'passed':accepted(fixed)and accepted(negative,True)}

def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for key in['prefix','node','report','work-dir','screen1-candidate','screen2-candidate','agent-candidate']:p.add_argument('--'+key,type=absolute,required=True)
 p.add_argument('--agent-sha256',required=True);p.add_argument('--timeout',type=float,default=60);a=p.parse_args(argv);prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);work,report=a.work_dir.resolve(),a.report.resolve();candidates={k:getattr(a,k+'_candidate').resolve(strict=True)for k in['screen1','screen2','agent']}
 if a.timeout<=0 or work.exists()or work.is_relative_to(prefix)or report.is_relative_to(prefix):p.error('Fresh work and output outside prefix required')
 doc={'schema':1,'passed':False,'prefix':str(prefix)};h,before=fingerprint(prefix);doc['prefixBeforeSha256']=h;ib=None
 try:
  ib=inputs(node,candidates);doc['inputsBeforeSha256']=ib;v=subprocess.run([str(node),'--version'],capture_output=True,text=True,env=environment(work),timeout=10);doc['actualNodeVersion']=v.stdout.strip()
  if v.returncode or v.stdout.strip()!='v24.22.3':raise ValueError('Exact official Node24.22.3 required')
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text())['version']!='0.2.3-alpha.2':raise ValueError('Alpha2 prefix required')
  work.mkdir(parents=True);doc['validation']=validate(prefix,node,work,a.timeout,candidates,a.agent_sha256)
 except(Exception,SystemExit)as e:doc['error']=str(e)
 finally:
  h,after=fingerprint(prefix);doc.update(prefixAfterSha256=h,prefixUnchanged=before==after,changedPaths=[r for r in sorted(before.keys()|after.keys())if before.get(r)!=after.get(r)])
  try:ia=inputs(node,candidates);doc.update(inputsAfterSha256=ia,inputsUnchanged=ib is not None and ib==ia)
  except(Exception,SystemExit)as e:doc.update(inputsUnchanged=False,inputHashError=str(e))
 doc['passed']=not doc.get('error')and doc['prefixUnchanged']and doc['inputsUnchanged']and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n');print(json.dumps({'passed':doc['passed'],'report':str(report)}));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
