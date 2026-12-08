#!/usr/bin/env python3
"""Exact Node24 finite replacement Office lazy evidence, not native conversion proof.
Old OfficeToPdf API is absent; tests adapt original mount/preabort intent to actual OfficeKit.
"""
import argparse,hashlib,importlib.util,json,os,re,subprocess,sys
from pathlib import Path
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
FIXTURE=HERE/'reviewed-office-lazy.test.mjs'
TARGET='node_modules/@deepseek-ai/dsh-office-kit/lib/index.js'
OLD='node_modules/@deepseek-ai/dsh-office-to-pdf/package.json'
LOCK=REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json'
MODES={'precancel':4,'memo':1,'retry':1}

def load():
 spec=importlib.util.spec_from_file_location('office_chain',HERE/'list-patch-drift.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def sha(path):
 d=hashlib.sha256()
 with path.open('rb')as f:
  for block in iter(lambda:f.read(1048576),b''):d.update(block)
 return d.hexdigest()

def fingerprint(prefix):
 rows={p.relative_to(prefix).as_posix():sha(p)for p in sorted(prefix.rglob('*'))if p.is_file()}
 return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),rows

def inputs(node):
 c=load();paths={Path(__file__).resolve(),FIXTURE,node,LOCK,HERE/'list-patch-drift.py',HERE/'port-map.txt',REPO/'runtime/lib/rtbuild.py',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json',REPO/'runtime/patches/office-converter-lazy.diff',REPO/'runtime/tests/office-converter-lazy.test.mjs'}
 paths.update((REPO/'runtime/patches').glob('*.diff'));paths.update(c.load_ports(HERE/'port-map.txt',REPO).values());return{str(p):sha(p)for p in sorted(paths)}

def environment(work):
 env={k:v for k,v in os.environ.items()if k.upper()in{'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','LANG','LC_ALL'}};env.update(TEMP=str(work),TMP=str(work),TMPDIR=str(work));return env

def module_format(prefix,rel):
 if rel.endswith('.cjs'):return'commonjs'
 if rel.endswith('.mjs'):return'module'
 parent=(prefix/rel).parent
 while parent.is_relative_to(prefix):
  p=parent/'package.json'
  if p.is_file():return'module'if json.loads(p.read_text(encoding='utf-8')).get('type')=='module'else'commonjs'
  if parent==prefix:break
  parent=parent.parent
 return'commonjs'

def check_identity(prefix):
 lock=json.loads(LOCK.read_text(encoding='utf-8'));rows=lock['packages'];new='node_modules/@deepseek-ai/dsh-office-kit'
 if 'node_modules/@deepseek-ai/dsh-office-to-pdf'in rows or(prefix/OLD).exists():raise ValueError('Old Office owner must be absent in actual alpha2 view')
 row=rows[new]
 if row['version']!='0.2.3-alpha.2':raise ValueError('Replacement lock version differs')
 installed=json.loads((prefix/new/'package.json').read_text(encoding='utf-8'))
 if installed.get('name')!='@deepseek-ai/dsh-office-kit'or installed.get('version')!=row['version']:raise ValueError('Replacement installed identity differs')
 if(prefix/'package-lock.json').read_bytes()!=LOCK.read_bytes():raise ValueError('Actual prefix lock bytes differ')
 return{'replacementPackage':'@deepseek-ai/dsh-office-kit','version':row['version'],'resolved':row['resolved'],'integrity':row['integrity'],'packageJsonSha256':sha(prefix/new/'package.json'),'originalTargetAbsent':True,'actualLockSha256':sha(prefix/'package-lock.json')}

def script_for(prefix,overlay,mode,work):
 modules={unquote((prefix/r).as_uri()).casefold():{'format':module_format(prefix,r),'source':s}for r,s in overlay.items()if r.endswith(('.js','.mjs','.cjs'))}
 target=unquote((prefix/TARGET).as_uri()).casefold()
 return("import{registerHooks}from'node:module';const modules="+json.dumps(modules)+";const target="+json.dumps(target)+";let hits=0;const loaded=[];registerHooks({load(u,c,next){const k=decodeURIComponent(u).toLowerCase();if(modules[k]){loaded.push(k);if(k===target)hits++;return{...modules[k],shortCircuit:true}}return next(u,c)}});"
 +'process.env.OFFICE_PREFIX='+json.dumps(str(prefix))+';process.env.OFFICE_PROBE_MODE='+json.dumps(mode)+';process.env.REVIEWED_OFFICE_WORK='+json.dumps(str(work))+';'
 +'await import('+json.dumps(FIXTURE.as_uri())+');'
 +"process.on('exit',()=>{console.log('# REVIEWED_OFFICE_HOOK '+JSON.stringify({targetHookHits:hits,loadedOverlayUrls:loaded}));if(hits!==1)process.exitCode=1});")

def counts(output):
 result={}
 for key in['tests','pass','fail','cancelled','skipped','todo']:
  matches=re.findall(r'^# '+key+r' (\d+)\s*$',output,re.M)
  if len(matches)!=1:raise ValueError('Missing/duplicate TAP '+key)
  result[key]=int(matches[0])
 return result

def accepted(run,mode):
 n=MODES[mode];expected={'mode':mode,'resolves':0 if mode=='precancel'else 1 if mode=='memo'else 2,'loads':0 if mode=='precancel'else 1,'sourceReads':0,'slots':0,'factoryCalls':0}
 return(not run.get('error')and run.get('exitCode')==0 and run.get('targetHookHits')==1 and run.get('counts')=={'tests':n,'pass':n,'fail':0,'cancelled':0,'skipped':0,'todo':0}and run.get('measurement')==expected)

def execute(node,script,work,timeout):
 argv=[str(node),'--test-reporter=tap','--input-type=module','-']
 try:
  p=subprocess.run(argv,input=script,capture_output=True,encoding='utf-8',errors='replace',env=environment(work),cwd=work,timeout=timeout)
  row={'argv':argv,'scriptSha256':hashlib.sha256(script.encode()).hexdigest(),'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  try:
   row['counts']=counts(p.stdout)
   for marker,destination in[('HOOK',None),('MEASURE','measurement')]:
    values=re.findall(r'^(?:# )+REVIEWED_OFFICE_'+marker+r' (.+)$',p.stdout,re.M)
    if len(values)!=1:raise ValueError('Missing/duplicate Office '+marker+' evidence')
    data=json.loads(values[0])
    if destination:row[destination]=data
    else:row.update(data)
  except ValueError as error:row['error']=str(error)
  return row
 except subprocess.TimeoutExpired:return{'argv':argv,'exitCode':None,'error':'timeout'}

def validate(prefix,node,work,timeout):
 identity=check_identity(prefix);c=load();rt=c.load_rtbuild(REPO);ports=c.load_ports(HERE/'port-map.txt',REPO);overlay={}
 rows=c.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before='office-converter-lazy.diff',overlay_out=overlay)
 if TARGET not in overlay:overlay[TARGET]=(prefix/TARGET).read_text(encoding='utf-8')
 runs={mode:execute(node,script_for(prefix,overlay,mode,work),work,timeout)for mode in MODES}
 return{'identity':identity,'predecessors':rows,'targetSha256':hashlib.sha256(overlay[TARGET].encode()).hexdigest(),'overlaySha256':{r:hashlib.sha256(s.encode()).hexdigest()for r,s in overlay.items()},'adaptation':'Original OfficeToPdf constructor/convert test maps to new actual OfficeKit constructor+four public queue operations; loadKit memo/retry are supplementary actual-method evidence. Old API cannot be imported in alpha2.',
 'controlledBoundary':'precancel uses no Kit substitution; memo/retry resolve only Kit module to no-execution factory fixture; real OfficeKit methods unchanged',
 'notProved':['native engine conversion/render/recalc','Remote/skill composition','registry retirement decision'],'runs':runs,'passed':all(accepted(run,mode)for mode,run in runs.items())}

def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute paths required')
 return p

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for key in['prefix','node','report','work-dir']:p.add_argument('--'+key,type=absolute,required=True)
 p.add_argument('--timeout',type=float,default=60);a=p.parse_args(argv);prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);report,work=a.report.resolve(),a.work_dir.resolve()
 if a.timeout<=0 or work.exists()or report.is_relative_to(prefix)or work.is_relative_to(prefix):p.error('Positive timeout, fresh work outside prefix required')
 doc={'schema':1,'prefix':str(prefix),'passed':False,'scope':'finite actual alpha2 OfficeKit lazy replacement; not native conversion or retirement approval'};h,before=fingerprint(prefix);doc['prefixBeforeSha256']=h;ib=None
 try:
  ib=inputs(node);doc['inputsBeforeSha256']=ib
  version=subprocess.run([str(node),'--version'],capture_output=True,text=True,env=environment(work),timeout=10);doc['actualNodeVersion']=version.stdout.strip()
  if version.returncode or version.stdout.strip()!='v24.22.3':raise ValueError('Exact Node v24.22.3 required')
  work.mkdir(parents=True);doc['validation']=validate(prefix,node,work,a.timeout)
 except(Exception,SystemExit)as error:doc['error']=str(error)
 finally:
  h,after=fingerprint(prefix);doc.update(prefixAfterSha256=h,prefixUnchanged=before==after,changedPaths=[r for r in sorted(before.keys()|after.keys())if before.get(r)!=after.get(r)])
  try:ia=inputs(node);doc.update(inputsAfterSha256=ia,inputsUnchanged=ib is not None and ib==ia)
  except(Exception,SystemExit)as error:doc.update(inputsUnchanged=False,inputHashError=str(error))
 doc['passed']=not doc.get('error')and doc['prefixUnchanged']and doc['inputsUnchanged']and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'report':str(report)}));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
