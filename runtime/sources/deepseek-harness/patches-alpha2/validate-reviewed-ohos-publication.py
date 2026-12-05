#!/usr/bin/env python3
"""Finite publication helpers/inode-lock acceptance; native integration stays pending.
No prefix writes; absolute CLI paths and separate report/work are required.
"""
import argparse,hashlib,importlib.util,json,os,re,subprocess,sys
from pathlib import Path
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
FIXTURE=HERE/'reviewed-ohos-publication.test.mjs'
SESSION='node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/index.js'
ATTACHMENT='node_modules/@deepseek-ai/dsh-attachment-local/lib/index.js'
COMPANION='node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/dsh-go-deletion.mjs'
CASES={'session':('zzzzzzz-ohos-session-publication.diff','zzzzzzz-ohos-session-publication-alpha2.diff',{SESSION:5},2),
       'atomic':('zzzzzzzz-ohos-atomic-publication.diff','zzzzzzzz-ohos-atomic-publication-alpha2.diff',{SESSION:1,ATTACHMENT:1},4)}

def load():
 s=importlib.util.spec_from_file_location('publication_chain',HERE/'list-patch-drift.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def sha(path):
 d=hashlib.sha256()
 with path.open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):d.update(b)
 return d.hexdigest()

def fingerprint(prefix):
 rows={p.relative_to(prefix).as_posix():sha(p)for p in sorted(prefix.rglob('*'))if p.is_file()}
 return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),rows

def inputs(node):
 c=load();paths={Path(__file__).resolve(),FIXTURE,node,HERE/'list-patch-drift.py',HERE/'port-map.txt',REPO/'runtime/lib/rtbuild.py',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json',REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json',REPO/'runtime/session-deletion/core.mjs'}
 paths.update((REPO/'runtime/patches').glob('*.diff'));paths.update(c.load_ports(HERE/'port-map.txt',REPO).values());paths.update(HERE/case[1]for case in CASES.values())
 return{str(p):sha(p)for p in sorted(paths)}

def module_format(prefix,relative):
 if relative.endswith('.cjs'):return'commonjs'
 if relative.endswith('.mjs'):return'module'
 parent=(prefix/relative).parent
 while parent.is_relative_to(prefix):
  package=parent/'package.json'
  if package.is_file():return'module'if json.loads(package.read_text(encoding='utf-8')).get('type')=='module'else'commonjs'
  if parent==prefix:break
  parent=parent.parent
 return'commonjs'

def environment(work):
 allowed={'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','LANG','LC_ALL'}
 env={k:v for k,v in os.environ.items()if k.upper()in allowed};env.update(TEMP=str(work),TMP=str(work),TMPDIR=str(work));return env

def counts(output):
 result={}
 for key in['tests','pass','fail','cancelled','skipped','todo']:
  found=re.findall(r'^# '+key+r' (\d+)\s*$',output,re.M)
  if len(found)!=1:raise ValueError('Missing/duplicate TAP count '+key)
  result[key]=int(found[0])
 return result

def accepted(run,stage):
 n=CASES[stage][3];hooks={'session':1}if stage=='session'else{'session':1,'attachment':1}
 return(not run.get('error')and run.get('exitCode')==0 and run.get('moduleHookHits')==hooks
  and run.get('counts')=={'tests':n,'pass':n,'fail':0,'cancelled':0,'skipped':0,'todo':0}
  and run.get('companionHookHits')==1)

def script_for(prefix,overlay,stage,work):
 modules={};instrumentation=[]
 for rel,source in overlay.items():
  if not rel.endswith(('.js','.mjs','.cjs')):continue
  exports=[]
  if rel==SESSION:exports=['publishOhosExclusive']+(['tryLockOhos']if stage=='session'else[])
  if rel==ATTACHMENT and stage=='atomic':exports=['publishOhosExclusive']
  if exports:
   source+='\nexport { '+', '.join(exports)+' };\n';instrumentation.append({'target':rel,'appendExports':exports})
  modules[unquote((prefix/rel).as_uri()).casefold()]={'format':module_format(prefix,rel),'source':source}
 companion_url=(prefix/COMPANION).as_uri();companion_key=unquote(companion_url).casefold()
 modules[companion_key]={'format':'module','source':(REPO/'runtime/session-deletion/core.mjs').read_text(encoding='utf-8')}
 targets={'session':unquote((prefix/SESSION).as_uri()).casefold()}
 if stage=='atomic':targets['attachment']=unquote((prefix/ATTACHMENT).as_uri()).casefold()
 script=("import{registerHooks}from'node:module';const modules="+json.dumps(modules)+";const targets="+json.dumps(targets)+";const hits=Object.fromEntries(Object.keys(targets).map(k=>[k,0]));let companionHits=0;const loaded=[];"
 +"registerHooks({resolve(s,c,next){if(s.endsWith('/dsh-go-deletion.mjs'))return{url:"+json.dumps(companion_url)+",shortCircuit:true};return next(s,c)},load(u,c,next){const k=decodeURIComponent(u).toLowerCase();if(modules[k]){loaded.push(k);for(const [n,v]of Object.entries(targets))if(k===v)hits[n]++;if(k==="+json.dumps(companion_key)+")companionHits++;return{...modules[k],shortCircuit:true}}return next(u,c)}});"
 +'process.env.REVIEWED_SESSION_URL='+json.dumps((prefix/SESSION).as_uri())+';process.env.REVIEWED_ATTACHMENT_URL='+json.dumps((prefix/ATTACHMENT).as_uri())+';process.env.REVIEWED_PUBLICATION_STAGE='+json.dumps(stage)+';process.env.REVIEWED_PUBLICATION_WORK='+json.dumps(str(work))+';'
 +'await import('+json.dumps(FIXTURE.as_uri())+');'
 +"process.on('exit',()=>{console.log('# REVIEWED_PUBLICATION_HOOK '+JSON.stringify({moduleHookHits:hits,companionHookHits:companionHits,loadedOverlayUrls:loaded}));if(Object.values(hits).some(n=>n!==1)||companionHits!==1)process.exitCode=1});")
 return script,instrumentation

def execute(node,source,work,timeout,syntax=False):
 argv=[str(node),*(['--check']if syntax else['--test-reporter=tap']),'--input-type=module','-']
 try:
  p=subprocess.run(argv,input=source,capture_output=True,encoding='utf-8',errors='replace',cwd=work,env=environment(work),timeout=timeout)
  result={'argv':argv,'scriptSha256':hashlib.sha256(source.encode()).hexdigest(),'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  if not syntax:
   try:
    result['counts']=counts(p.stdout);found=re.findall(r'^# REVIEWED_PUBLICATION_HOOK (.+)$',p.stdout,re.M)
    if len(found)!=1:raise ValueError('Missing/duplicate publication hook evidence')
    result.update(json.loads(found[0]))
   except ValueError as e:result['error']=str(e)
  return result
 except subprocess.TimeoutExpired:return{'argv':argv,'exitCode':None,'error':'timeout'}

def validate(prefix,node,work,timeout):
 c=load();rt=c.load_rtbuild(REPO);ports=c.load_ports(HERE/'port-map.txt',REPO)
 for original,name,_,_ in CASES.values():
  path=(HERE/name).resolve(strict=True)
  if original in ports and ports[original]!=path:raise ValueError('Map disagrees with reviewed publication candidate')
  ports[original]=path
 report=[]
 for stage,(original,name,expected,_)in CASES.items():
  overlay={};rows=c.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=original,overlay_out=overlay)
  if stage=='atomic'and not any(row['patch']==CASES['session'][0]and row['status']=='applies'for row in rows):raise ValueError('Atomic stage requires complete session predecessor')
  parsed=rt.parse_unified_diff((HERE/name).read_text(encoding='utf-8'));manifest={}
  if len(parsed)!=len(expected)or{rel:len(hs)for rel,hs in parsed}!=expected:raise ValueError('Publication target/hunk manifest differs')
  staged={}
  for rel,hs in parsed:
   raw=overlay.get(rel)
   if raw is None:raw=(prefix/rel).read_text(encoding='utf-8',errors='surrogateescape')
   staged[rel]=rt.apply_hunks(raw,hs,name);manifest[rel]={'beforeSha256':hashlib.sha256(raw.encode()).hexdigest(),'fixedSha256':hashlib.sha256(staged[rel].encode()).hexdigest(),'hunks':len(hs)}
  overlay.update(staged);syntax={rel:execute(node,s,work,timeout,True)for rel,s in staged.items()}
  script,inst=script_for(prefix,overlay,stage,work);behavior=execute(node,script,work,timeout)
  report.append({'stage':stage,'candidateSha256':sha(HERE/name),'manifest':manifest,'predecessors':rows,'syntax':syntax,'behavior':behavior,'instrumentation':inst,
   'controlledBoundaries':['test-visible exports only','atomic publish service recording seam; not native linked binding','deletion companion real repository core source loaded in memory'],
   'pending':['original publication integration7','exact-product native linked binding/worker locks/renameNoReplace/ownership recovery'],
   'passed':all(s['exitCode']==0 for s in syntax.values())and accepted(behavior,stage)})
 return{'cases':report,'passed':len(report)==2 and all(row['passed']for row in report)}

def supported_node(value):
 match=re.fullmatch(r'v(\d+)\.(\d+)\.(\d+)',value)
 if not match:return False
 major,minor,patch=map(int,match.groups())
 return major==24 and (minor,patch)>=(22,3) or (major,minor,patch)>=(26,13,1)


def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for name in['prefix','node','report','work-dir']:p.add_argument('--'+name,type=absolute,required=True)
 p.add_argument('--timeout',type=float,default=60);a=p.parse_args(argv)
 prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);report,work=a.report.resolve(),a.work_dir.resolve()
 if a.timeout<=0 or report.is_relative_to(prefix)or work.is_relative_to(prefix)or work.exists():p.error('Positive timeout, fresh work and outputs outside prefix required')
 doc={'schema':1,'prefix':str(prefix),'scope':'finite desktop session fallback/inode lock and publication delegation only; native integration pending','passed':False};h,before=fingerprint(prefix);doc['prefixBeforeSha256']=h;ib=None
 try:
  ib=inputs(node);doc['inputsBeforeSha256']=ib
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text())['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha2')
  version=subprocess.run([str(node),'--version'],capture_output=True,text=True,env=environment(work),timeout=10)
  actual=version.stdout.strip();doc['actualNodeVersion']=actual
  if version.returncode or not supported_node(actual):raise ValueError('Node outside locked alpha2 supported range')
  work.mkdir(parents=True);doc['validation']=validate(prefix,node,work,a.timeout)
 except(Exception,SystemExit)as e:doc['error']=str(e)
 finally:
  h,after=fingerprint(prefix);doc.update(prefixAfterSha256=h,prefixUnchanged=before==after,changedPaths=[r for r in sorted(before.keys()|after.keys())if before.get(r)!=after.get(r)])
  try:ia=inputs(node);doc.update(inputsAfterSha256=ia,inputsUnchanged=ib is not None and ib==ia)
  except(Exception,SystemExit)as e:doc.update(inputsUnchanged=False,inputHashError=str(e))
 doc['passed']=not doc.get('error')and doc['prefixUnchanged']and doc['inputsUnchanged']and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'report':str(report)}));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
