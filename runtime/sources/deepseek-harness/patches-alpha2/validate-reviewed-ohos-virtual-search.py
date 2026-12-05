#!/usr/bin/env python3
"""Finite actual virtual resolver/bash/search argv stages; no real subprocess execution.
Complete natural predecessor overlays; same-stage inverse, prefix/input hash checks.
"""
import argparse,hashlib,importlib.util,json,os,re,subprocess,sys
from pathlib import Path
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
FIXTURE=HERE/'reviewed-ohos-virtual-search.test.mjs'
BASH='node_modules/@deepseek-ai/dsh-tool-bash/lib/index.js'
RG='node_modules/@deepseek-ai/dsh-util-ripgrep/lib/index.js'
SEARCH='node_modules/@deepseek-ai/dsh-tool-fs-search/lib/index.js'
CASES={'virtual':('ohos-virtual-process.diff','ohos-virtual-process-alpha2.diff',{BASH:2,RG:1}),
 'confinement':('zzzzzzzzz-ohos-search-confinement.diff','zzzzzzzzz-ohos-search-confinement-alpha2.diff',{SEARCH:1})}
FAILURES={'virtual':['actual new ripgrep resolver returns the virtual executable before native lookup','actual bash description exposes virtual commands and original instructions'],
 'confinement':['actual search prepares the complete argv and spawns the unchanged ticket exactly once','actual search rejects absent confinement or session root before any spawn']}

def load():
 s=importlib.util.spec_from_file_location('virtual_chain',HERE/'list-patch-drift.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def sha(path):
 d=hashlib.sha256()
 with path.open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):d.update(b)
 return d.hexdigest()

def fingerprint(prefix):
 rows={p.relative_to(prefix).as_posix():sha(p)for p in sorted(prefix.rglob('*'))if p.is_file()}
 return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),rows

def inputs(node):
 c=load();paths={Path(__file__).resolve(),FIXTURE,node,HERE/'list-patch-drift.py',HERE/'port-map.txt',REPO/'runtime/lib/rtbuild.py',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json',REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json'}
 paths.update((REPO/'runtime/patches').glob('*.diff'));paths.update(c.load_ports(HERE/'port-map.txt',REPO).values());paths.update(HERE/name for _,name,_ in CASES.values());return{str(p):sha(p)for p in sorted(paths)}

def module_format(prefix,relative):
 if relative.endswith('.cjs'):return'commonjs'
 if relative.endswith('.mjs'):return'module'
 parent=(prefix/relative).parent
 while parent.is_relative_to(prefix):
  if(parent/'package.json').is_file():return'module'if json.loads((parent/'package.json').read_text(encoding='utf-8')).get('type')=='module'else'commonjs'
  if parent==prefix:break
  parent=parent.parent
 return'commonjs'

def environment(work):
 env={k:v for k,v in os.environ.items()if k.upper()in{'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','LANG','LC_ALL'}};env.update(TEMP=str(work),TMP=str(work),TMPDIR=str(work));return env

def counts(output):
 rows={}
 for key in['tests','pass','fail','cancelled','skipped','todo']:
  hits=re.findall(r'^# '+key+r' (\d+)\s*$',output,re.M)
  if len(hits)!=1:raise ValueError('Missing/duplicate TAP '+key)
  rows[key]=int(hits[0])
 return rows

def accepted(run,stage,fixed):
 n=0 if fixed else 2;hooks={'bash':1,'ripgrep':1}if stage=='virtual'else{'search':1,'ripgrep':1}
 return(not run.get('error')and run.get('exitCode')==int(n>0)and run.get('moduleHookHits')==hooks and run.get('counts')=={'tests':3,'pass':3-n,'fail':n,'cancelled':0,'skipped':0,'todo':0}and run.get('failedTests')==([]if fixed else FAILURES[stage]))

def inverse(source,hunks):
 for old,new in reversed(hunks):
  if source.count(new)!=1:raise ValueError('Inverse hunk must occur exactly once')
  source=source.replace(new,old,1)
 return source

def script_for(prefix,overlay,stage):
 modules={}
 for rel,source in overlay.items():
  if not rel.endswith(('.js','.mjs','.cjs')):continue
  if stage=='virtual'and rel==BASH:source+='\nexport { bashDescription };\n'
  modules[unquote((prefix/rel).as_uri()).casefold()]={'format':module_format(prefix,rel),'source':source}
 targets={'bash':BASH,'ripgrep':RG}if stage=='virtual'else{'search':SEARCH,'ripgrep':RG}
 wanted={n:unquote((prefix/r).as_uri()).casefold()for n,r in targets.items()}
 script="import{registerHooks}from'node:module';const modules="+json.dumps(modules)+";const wanted="+json.dumps(wanted)+";const hits=Object.fromEntries(Object.keys(wanted).map(k=>[k,0]));const loaded=[];registerHooks({load(u,c,next){const k=decodeURIComponent(u).toLowerCase();if(modules[k]){loaded.push(k);for(const[n,v]of Object.entries(wanted))if(k===v)hits[n]++;return{...modules[k],shortCircuit:true}}return next(u,c)}});"
 for key,rel in[('REVIEWED_BASH_URL',BASH),('REVIEWED_RG_URL',RG),('REVIEWED_SEARCH_URL',SEARCH)]:script+='process.env.'+key+'='+json.dumps((prefix/rel).as_uri())+';'
 return script+'process.env.REVIEWED_VIRTUAL_STAGE='+json.dumps(stage)+';await import('+json.dumps(FIXTURE.as_uri())+');'+"process.on('exit',()=>{console.log('# REVIEWED_VIRTUAL_HOOK '+JSON.stringify({moduleHookHits:hits,loadedOverlayUrls:loaded}));if(Object.values(hits).some(n=>n!==1))process.exitCode=1});"

def execute(node,source,work,timeout,syntax=False):
 argv=[str(node),*(['--check']if syntax else['--test-reporter=tap']),'--input-type=module','-']
 try:
  p=subprocess.run(argv,input=source,capture_output=True,encoding='utf-8',errors='replace',cwd=work,env=environment(work),timeout=timeout)
  row={'argv':argv,'scriptSha256':hashlib.sha256(source.encode()).hexdigest(),'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  if not syntax:
   try:
    row['counts']=counts(p.stdout);hits=re.findall(r'^# REVIEWED_VIRTUAL_HOOK (.+)$',p.stdout,re.M)
    if len(hits)!=1:raise ValueError('Missing/duplicate hook evidence')
    row.update(json.loads(hits[0]));row['failedTests']=re.findall(r'^not ok \d+ - (.+)$',p.stdout,re.M)
   except ValueError as e:row['error']=str(e)
  return row
 except subprocess.TimeoutExpired:return{'argv':argv,'exitCode':None,'error':'timeout'}

def validate(prefix,node,work,timeout):
 c=load();rt=c.load_rtbuild(REPO);ports=c.load_ports(HERE/'port-map.txt',REPO)
 for original,name,_ in CASES.values():
  path=(HERE/name).resolve(strict=True)
  if original in ports and ports[original]!=path:raise ValueError('Map candidate disagreement')
  ports[original]=path
 report=[]
 for stage,(original,name,expected)in CASES.items():
  before={};rows=c.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=original,overlay_out=before)
  if stage=='confinement'and not any(r['patch']==CASES['virtual'][0]and r['status']=='applies'for r in rows):raise ValueError('Missing complete virtual predecessor')
  parsed=rt.parse_unified_diff((HERE/name).read_text(encoding='utf-8'))
  if len(parsed)!=len(expected)or{rel:len(hs)for rel,hs in parsed}!=expected:raise ValueError('Complete target/hunk manifest differs')
  fixed=dict(before);manifest={}
  for rel,hs in parsed:
   if rel not in before:before[rel]=(prefix/rel).read_text(encoding='utf-8',errors='surrogateescape')
   fixed[rel]=rt.apply_hunks(before[rel],hs,name);manifest[rel]={'hunks':len(hs),'beforeSha256':hashlib.sha256(before[rel].encode()).hexdigest(),'fixedSha256':hashlib.sha256(fixed[rel].encode()).hexdigest()}
  if RG not in before:before[RG]=(prefix/RG).read_text(encoding='utf-8');fixed.setdefault(RG,before[RG])
  negative=dict(fixed)
  for rel,hs in parsed:
   negative[rel]=inverse(fixed[rel],hs)
   if negative[rel]!=before[rel]:raise ValueError('Inverse differs from same-layer baseline')
  syntax={rel:execute(node,fixed[rel],work,timeout,True)for rel,_ in parsed}
  arms={arm:execute(node,script_for(prefix,overlay,stage),work,timeout)for arm,overlay in[('baseline',before),('fixed',fixed),('negative',negative)]}
  report.append({'stage':stage,'candidateSha256':sha(HERE/name),'manifest':manifest,'predecessors':rows,'syntax':syntax,'arms':arms,'inverse':{'matchesPerHunk':1,'equalsBaseline':True},'instrumentation':['append bashDescription export only'if stage=='virtual'else'none: runRipgrep and resolveRgPath public exports'],'controlledBoundary':'recording subprocess.prepare/spawn; actual nonOH spawnRipgrep is executed, OS executable is not','overlaySha256':{r:hashlib.sha256(s.encode()).hexdigest()for r,s in fixed.items()},'passed':all(r['exitCode']==0 for r in syntax.values())and all(accepted(run,stage,arm=='fixed')for arm,run in arms.items())})
 return{'cases':report,'passed':len(report)==2 and all(r['passed']for r in report)}

def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for name in['prefix','node','report','work-dir']:p.add_argument('--'+name,type=absolute,required=True)
 p.add_argument('--timeout',type=float,default=60);a=p.parse_args(argv);prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);report,work=a.report.resolve(),a.work_dir.resolve()
 if a.timeout<=0 or report.is_relative_to(prefix)or work.is_relative_to(prefix):p.error('Positive timeout and outputs outside prefix required')
 doc={'schema':1,'prefix':str(prefix),'scope':'finite actual virtual resolver/bash/search argv with controlled subprocess seam; no native rg engine or lifecycle integration proof','passed':False};h,before=fingerprint(prefix);doc['prefixBeforeSha256']=h;ib=None
 try:
  ib=inputs(node);doc['inputsBeforeSha256']=ib
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text())['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha2')
  work.mkdir(parents=True,exist_ok=True);doc['validation']=validate(prefix,node,work,a.timeout)
 except(Exception,SystemExit)as e:doc['error']=str(e)
 finally:
  h,after=fingerprint(prefix);doc.update(prefixAfterSha256=h,prefixUnchanged=before==after,changedPaths=[r for r in sorted(before.keys()|after.keys())if before.get(r)!=after.get(r)])
  try:ia=inputs(node);doc.update(inputsAfterSha256=ia,inputsUnchanged=ib is not None and ib==ia)
  except(Exception,SystemExit)as e:doc.update(inputsUnchanged=False,inputHashError=str(e))
 doc['passed']=not doc.get('error')and doc['prefixUnchanged']and doc['inputsUnchanged']and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'report':str(report)}));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
