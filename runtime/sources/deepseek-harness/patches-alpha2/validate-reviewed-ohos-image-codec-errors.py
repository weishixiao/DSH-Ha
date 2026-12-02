#!/usr/bin/env python3
"""Finite five actual codec error paths; not successful encode/shrink/cache/HAP proof."""
import argparse,hashlib,importlib.util,json,os,re,subprocess,sys
from pathlib import Path
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
FIXTURE=HERE/'reviewed-ohos-image-codec-errors.test.mjs'
ORIGINAL='ohos-image-codec.diff'
TARGET='node_modules/@deepseek-ai/dsh-attachment-local/lib/index.js'
CODEC_SHA='883322e61d4d3df5cfba969a3fb66ff13950eb7f930fcd2bc9c6d08af3790ee4'
SOURCES=[('recall','companion-recall-gates.diff','29bdb1e3aba0728b4e2591f58b4173422f11ebd4d3b84a99bcd4ef265a001f9a'),('signals','companion-signals.diff','0bf1e7301bb65b9f4894ce9f4d7fb203fb367f4a4d939cdcfedf91030feb604d'),('phone','companion-phone-memory-request.diff','53401fc4eb7cb652859e70800390176679dae019686aa5af4664f20446e38e2e'),('aux','companion-auxiliary-single-request.diff','cea4497a8885640842467e0701948eabf1723285d9d8159f725d37c590c47521'),('chat','companion-chat-usage-receipts.diff','fd1cb8f96b19acdc37bffdf6e806d265f2fe502ab478df46e9ea5e24689e67ae'),('session-publication','zzzzzzz-ohos-session-publication.diff','6b83cbbc61090c0be79f791172b302f000b0b3b43d2835b0d99ee6d913b7b0c9'),('atomic-publication','zzzzzzzz-ohos-atomic-publication.diff','79de97d17623157efc7296d1049d682682b1bec9104e6350a7ff372a8e7902fb')]
# Fourteen original responsibility anchors remain distinct from generated diff hunk count.
RESPONSIBILITIES=[('codec contract','function requireOhosImageCodec()'),('probe route','return callOhosImage("probe", [data]'),('detect route','return callOhosImage("detect", [data, limits]'),('normalize route','await encodeOhosImage(data, { width, height, maxBytes: policy.maxBytes })'),('owned file view','function imageFileBytes('),('source read','imageFileBytes(await readFile(path, { signal }))'),('dual budget descriptor','maxImageBytes: target.maxImageBytes'),('preferred resize loop','maxBytes: target.imageTargetBytes'),('cached hard cap','if (data.byteLength > target.maxImageBytes) return void 0;'),('encode proof','ohosEncodedImages.has('),('owner request reader','async function readRequestImage('),('owner cleanup','owner.active = false'),('inflight identity','resize: this.requestImageResizePolicy'),('shared owner dispatch','this[ohosRequestImage](attachment, target, sharedSignal)')]


def load():
 s=importlib.util.spec_from_file_location('codec_chain',HERE/'list-patch-drift.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def sha(path):
 d=hashlib.sha256()
 with path.open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):d.update(b)
 return d.hexdigest()

def fingerprint(prefix):
 rows={p.relative_to(prefix).as_posix():sha(p)for p in sorted(prefix.rglob('*'))if p.is_file()};return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),rows

def inputs(node,candidate,sources):
 c=load();paths={Path(__file__).resolve(),FIXTURE,node,candidate,HERE/'list-patch-drift.py',HERE/'port-map.txt',REPO/'runtime/lib/rtbuild.py',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json',REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json'}
 paths.update((REPO/'runtime/patches').glob('*.diff'));paths.update(c.load_ports(HERE/'port-map.txt',REPO).values());paths.update(sources.values());return{str(p):sha(p)for p in sorted(paths)}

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

def counts(output):
 result={}
 for key in['tests','pass','fail','cancelled','skipped','todo']:
  found=re.findall(r'^# '+key+r' (\d+)\s*$',output,re.M)
  if len(found)!=1:raise ValueError('Missing/duplicate TAP '+key)
  result[key]=int(found[0])
 return result

def accepted(run):
 return(not run.get('error')and run.get('exitCode')==0 and run.get('targetHookHits')==1 and run.get('counts')=={'tests':5,'pass':5,'fail':0,'cancelled':0,'skipped':0,'todo':0})

def responsibility_manifest(source):
 result=[]
 for name,token in RESPONSIBILITIES:
  if token not in source:raise ValueError('Missing original codec responsibility: '+name)
  result.append({'name':name,'anchorOccurrences':source.count(token)})
 return result

def script_for(prefix,overlay,work):
 modules={}
 for rel,source in overlay.items():
  if not rel.endswith(('.js','.mjs','.cjs')):continue
  if rel==TARGET:source+='\nexport { createRequestImage, probeImage, detectImage, normalizedImagePath };\n'
  modules[unquote((prefix/rel).as_uri()).casefold()]={'format':module_format(prefix,rel),'source':source}
 target=unquote((prefix/TARGET).as_uri()).casefold()
 return("import{registerHooks}from'node:module';const modules="+json.dumps(modules)+";const target="+json.dumps(target)+";let hits=0;const loaded=[];registerHooks({load(u,c,next){const k=decodeURIComponent(u).toLowerCase();if(modules[k]){loaded.push(k);if(k===target)hits++;return{...modules[k],shortCircuit:true}}return next(u,c)}});"
 +'process.env.CODEC_ATTACHMENT_URL='+json.dumps((prefix/TARGET).as_uri())+';process.env.CODEC_CORDIS_URL='+json.dumps((prefix/'node_modules/@deepseek-ai/cordis/lib/index.js').as_uri())+';process.env.REVIEWED_CODEC_WORK='+json.dumps(str(work))+';await import('+json.dumps(FIXTURE.as_uri())+');'
 +"process.on('exit',()=>{console.log('# REVIEWED_CODEC_HOOK '+JSON.stringify({targetHookHits:hits,loadedOverlayUrls:loaded}));if(hits!==1)process.exitCode=1});")

def execute(node,source,work,timeout,syntax=False):
 argv=[str(node),*(['--check']if syntax else['--test-reporter=tap']),'--input-type=module','-']
 try:
  p=subprocess.run(argv,input=source,capture_output=True,encoding='utf-8',errors='replace',cwd=work,env=environment(work),timeout=timeout)
  row={'argv':argv,'scriptSha256':hashlib.sha256(source.encode()).hexdigest(),'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  if not syntax:
   try:
    row['counts']=counts(p.stdout);found=re.findall(r'^# REVIEWED_CODEC_HOOK (.+)$',p.stdout,re.M)
    if len(found)!=1:raise ValueError('Missing/duplicate codec hook evidence')
    row.update(json.loads(found[0]))
   except ValueError as e:row['error']=str(e)
  return row
 except subprocess.TimeoutExpired:return{'argv':argv,'exitCode':None,'error':'timeout'}

def validate(prefix,node,work,timeout,candidate,sources):
 if sha(candidate)!=CODEC_SHA:raise ValueError('Frozen full codec candidate changed')
 c=load();rt=c.load_rtbuild(REPO);ports=c.load_ports(HERE/'port-map.txt',REPO);order=rt.patch_names(str(REPO/'runtime/patches'));identities=[]
 for key,suffix,expected in SOURCES:
  path=sources[key]
  if sha(path)!=expected:raise ValueError('Explicit source identity changed: '+key)
  names=[n for n in order if n.endswith(suffix)]
  if len(names)!=1:raise ValueError('Ambiguous explicit source '+key)
  ports[names[0]]=path;identities.append({'key':key,'original':names[0],'candidate':str(path),'sha256':expected})
 overlay={};rows=c.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=overlay)
 if any(not any(r['patch']==i['original']and r['status']=='applies'for r in rows)for i in identities):raise ValueError('Explicit predecessor did not apply')
 parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
 if len(parsed)!=1 or parsed[0][0]!=TARGET or not parsed[0][1]:raise ValueError('Codec must retain complete single original owner')
 raw=overlay.get(TARGET)
 if raw is None:raw=(prefix/TARGET).read_text(encoding='utf-8')
 fixed=rt.apply_hunks(raw,parsed[0][1],candidate.name);manifest=responsibility_manifest(fixed);overlay[TARGET]=fixed
 syntax=execute(node,fixed,work,timeout,True);behavior=execute(node,script_for(prefix,overlay,work),work,timeout)
 return{'candidateSha256':sha(candidate),'originalResponsibilityCount':14,'responsibilities':manifest,'diffHunks':len(parsed[0][1]),'target':TARGET,'beforeSha256':hashlib.sha256(raw.encode()).hexdigest(),'fixedSha256':hashlib.sha256(fixed.encode()).hexdigest(),'explicitSources':identities,'predecessors':rows,'syntax':syntax,'behavior':behavior,'instrumentation':{'appendExports':['createRequestImage','probeImage','detectImage','normalizedImagePath'],'platform':'process.platform changed by test only, not actual OH runtime','sourceMethodsUnchanged':True},'pending':['successful native encode/shrink loop behavior','real cache publication proof/ownership','HAP codec/library loading and retirement'],'passed':syntax['exitCode']==0 and accepted(behavior)}

def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for key in['prefix','node','report','work-dir','candidate']+[key+'-candidate'for key,_,_ in SOURCES]:p.add_argument('--'+key,type=absolute,required=True)
 p.add_argument('--timeout',type=float,default=60);a=p.parse_args(argv);prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);work,report=a.work_dir.resolve(),a.report.resolve();candidate=a.candidate.resolve(strict=True);sources={key:getattr(a,key.replace('-','_')+'_candidate').resolve(strict=True)for key,_,_ in SOURCES}
 if a.timeout<=0 or work.exists()or work.is_relative_to(prefix)or report.is_relative_to(prefix):p.error('Fresh work and outputs outside prefix required')
 doc={'schema':1,'passed':False,'prefix':str(prefix),'scope':'finite actual complete codec JS error/budget/cancel/store-source tests with process.platform seam; not true OH/native success'};h,before=fingerprint(prefix);doc['prefixBeforeSha256']=h;ib=None
 try:
  ib=inputs(node,candidate,sources);doc['inputsBeforeSha256']=ib;v=subprocess.run([str(node),'--version'],capture_output=True,text=True,env=environment(work),timeout=10);doc['actualNodeVersion']=v.stdout.strip()
  if v.returncode or v.stdout.strip()!='v24.22.3':raise ValueError('Exact official Node24.22.3 required')
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text())['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha2 input')
  work.mkdir(parents=True);doc['validation']=validate(prefix,node,work,a.timeout,candidate,sources)
 except(Exception,SystemExit)as e:doc['error']=str(e)
 finally:
  h,after=fingerprint(prefix);doc.update(prefixAfterSha256=h,prefixUnchanged=before==after,changedPaths=[r for r in sorted(before.keys()|after.keys())if before.get(r)!=after.get(r)])
  try:ia=inputs(node,candidate,sources);doc.update(inputsAfterSha256=ia,inputsUnchanged=ib is not None and ib==ia)
  except(Exception,SystemExit)as e:doc.update(inputsUnchanged=False,inputHashError=str(e))
 doc['passed']=not doc.get('error')and doc['prefixUnchanged']and doc['inputsUnchanged']and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'report':str(report)}));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
