#!/usr/bin/env python3
"""Finite actual OH composition methods; four complete responsibilities, no native success claim."""
import argparse,hashlib,importlib.util,json,os,re,subprocess,sys
from pathlib import Path
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
ORIGINAL='zzzzzzzzzzzz-ohos-composition.diff'
CANDIDATE='zzzzzzzzzzzz-ohos-composition-alpha2.diff'
FIXTURE=HERE/'reviewed-ohos-composition.test.mjs'
SHARP='node_modules/@deepseek-ai/dsh-attachment-local/lib/index.js'
SPEECH='node_modules/@deepseek-ai/dsh-experimental-speech-to-text-sensevoice/lib/index.js'
OFFICE='node_modules/@deepseek-ai/dsh-office-kit/lib/index.js'
SKILL='node_modules/@deepseek-ai/dsh-skill-office/lib/index.js'
OLD='node_modules/@deepseek-ai/dsh-office-to-pdf/lib/index.js'
TARGETS={SHARP:1,SPEECH:1,OFFICE:2,SKILL:1}
MODES={'methods':[OFFICE],'remote-skill':[OFFICE,SKILL],'sharp-speech':[SHARP,SPEECH]}
FAILURES={'methods':['OH public '+method+' refuses before Kit import and slot allocation'for method in['convert','renderImages','convertTo','recalculate']],
 'remote-skill':['actual Remote render authorizes source and preserves OH unavailable reason and actionable text','actual asset provider preserves metadata and adds OH guidance only to loaded content'],
 'sharp-speech':['actual Sharp boundary on OH rejects before loading codec','actual speech runtime OH failure is explicit and does not inspect model paths']}

def load():
 s=importlib.util.spec_from_file_location('composition_chain',HERE/'list-patch-drift.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

def sha(p):
 d=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):d.update(b)
 return d.hexdigest()

def fingerprint(prefix):
 rows={p.relative_to(prefix).as_posix():sha(p)for p in sorted(prefix.rglob('*'))if p.is_file()};return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest(),rows

def inputs(node):
 c=load();paths={Path(__file__).resolve(),FIXTURE,node,HERE/CANDIDATE,HERE/'list-patch-drift.py',HERE/'port-map.txt',REPO/'runtime/lib/rtbuild.py',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json',REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json'}
 paths.update((REPO/'runtime/patches').glob('*.diff'));paths.update(c.load_ports(HERE/'port-map.txt',REPO).values());return{str(p):sha(p)for p in sorted(paths)}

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
 e={k:v for k,v in os.environ.items()if k.upper()in{'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','LANG','LC_ALL'}};e.update(TEMP=str(work),TMP=str(work),TMPDIR=str(work));return e

def counts(output):
 result={}
 for key in['tests','pass','fail','cancelled','skipped','todo']:
  hit=re.findall(r'^# '+key+r' (\d+)\s*$',output,re.M)
  if len(hit)!=1:raise ValueError('Missing/duplicate TAP '+key)
  result[key]=int(hit[0])
 return result

def accepted(run,mode,fixed):
 fail=0 if fixed else len(FAILURES[mode])
 return(not run.get('error')and run.get('exitCode')==int(fail>0)and run.get('targetHookHits')==[1]*len(MODES[mode])and run.get('counts')=={'tests':4,'pass':4-fail,'fail':fail,'cancelled':0,'skipped':0,'todo':0}and run.get('failedTests')==([]if fixed else FAILURES[mode]))

def inverse(source,hunks):
 for old,new in reversed(hunks):
  if source.count(new)!=1:raise ValueError('Inverse must match each exact hunk once')
  source=source.replace(new,old,1)
 return source

def identity(prefix):
 lock=json.loads((REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json').read_text(encoding='utf-8'))['packages']
 if 'node_modules/@deepseek-ai/dsh-office-to-pdf'in lock or(prefix/OLD).exists():raise ValueError('Unexpected old Office owner')
 for name in['dsh-office-kit','dsh-skill-office']:
  row=json.loads((prefix/'node_modules/@deepseek-ai'/name/'package.json').read_text(encoding='utf-8'))
  if row.get('version')!='0.2.3-alpha.2'or row.get('name')!='@deepseek-ai/'+name:raise ValueError('Replacement identity changed')
 return{'oldOfficeAbsent':True,'oldResponsibilitiesMappedTo':{'convertBytes':'OfficeKit.runOperation','RemoteError':'OfficeKit.renderFile','officeRuntime':'skill-office real readSkill parsed-content provider'},'originalOtherTargetsPreserved':[SHARP,SPEECH]}

def script_for(prefix,overlay,mode):
 modules={};instrumentation=[]
 for rel,source in overlay.items():
  if not rel.endswith(('.js','.mjs','.cjs')):continue
  export='requireSharp'if mode=='sharp-speech'and rel==SHARP else'resolveRuntime'if mode=='sharp-speech'and rel==SPEECH else None
  if export:source+='\nexport { '+export+' };\n';instrumentation.append({'target':rel,'appendExport':export})
  modules[unquote((prefix/rel).as_uri()).casefold()]={'format':module_format(prefix,rel),'source':source}
 wanted=[unquote((prefix/r).as_uri()).casefold()for r in MODES[mode]];virtual=(HERE/'noexecution-sharp-boundary.cjs').as_uri()
 script="import{registerHooks}from'node:module';const modules="+json.dumps(modules)+";const wanted="+json.dumps(wanted)+";const hits=wanted.map(()=>0);globalThis[Symbol.for('reviewed.sharp.loads')]=0;registerHooks({resolve(s,c,next){if(s==='sharp')return{url:"+json.dumps(virtual)+",shortCircuit:true};"
 # A converter lookup is forbidden for these OH method tests, also on the bad baseline.
 script+="if(s==='@deepseek-ai/libreoffice-kit'&&"+json.dumps(mode)+"!=='sharp-speech')throw Object.assign(Error('controlled missing Kit boundary; no native conversion'),{code:'ERR_MODULE_NOT_FOUND'});return next(s,c)},load(u,c,next){if(u==="+json.dumps(virtual)+"){globalThis[Symbol.for('reviewed.sharp.loads')]++;return{format:'commonjs',shortCircuit:true,source:'module.exports=function(){throw Error(\"native codec must not execute\")};'}}const k=decodeURIComponent(u).toLowerCase();if(modules[k]){wanted.forEach((v,i)=>{if(k===v)hits[i]++});return{...modules[k],shortCircuit:true}}return next(u,c)}});"
 script+='process.env.REVIEWED_COMPOSITION_PREFIX='+json.dumps(str(prefix))+';process.env.REVIEWED_COMPOSITION_MODE='+json.dumps(mode)+';process.env.REVIEWED_SHARP_URL='+json.dumps((prefix/SHARP).as_uri())+';process.env.REVIEWED_SPEECH_URL='+json.dumps((prefix/SPEECH).as_uri())+';await import('+json.dumps(FIXTURE.as_uri())+');'
 script+="process.on('exit',()=>{console.log('# REVIEWED_COMPOSITION_HOOK '+JSON.stringify({targetHookHits:hits}));if(hits.some(n=>n!==1))process.exitCode=1});"
 return script,instrumentation

def execute(node,script,work,timeout,syntax=False):
 argv=[str(node),*(['--check']if syntax else['--test-reporter=tap']),'--input-type=module','-']
 try:
  p=subprocess.run(argv,input=script,capture_output=True,encoding='utf-8',errors='replace',cwd=work,env=environment(work),timeout=timeout)
  r={'argv':argv,'scriptSha256':hashlib.sha256(script.encode()).hexdigest(),'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  if not syntax:
   try:
    r['counts']=counts(p.stdout);evidence=re.findall(r'^# REVIEWED_COMPOSITION_HOOK (.+)$',p.stdout,re.M)
    if len(evidence)!=1:raise ValueError('Missing/duplicate target hook evidence')
    r.update(json.loads(evidence[0]));r['failedTests']=re.findall(r'^not ok \d+ - (.+)$',p.stdout,re.M)
   except ValueError as e:r['error']=str(e)
  return r
 except subprocess.TimeoutExpired:return{'argv':argv,'exitCode':None,'error':'timeout'}

def validate(prefix,node,work,timeout):
 mapped=identity(prefix);c=load();rt=c.load_rtbuild(REPO);ports=c.load_ports(HERE/'port-map.txt',REPO);candidate=(HERE/CANDIDATE).resolve(strict=True)
 if ORIGINAL in ports and ports[ORIGINAL]!=candidate:raise ValueError('Map candidate disagreement')
 ports[ORIGINAL]=candidate;before={};rows=c.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=before)
 parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
 if len(parsed)!=4 or{r:len(h)for r,h in parsed}!=TARGETS:raise ValueError('Full original four-target responsibility manifest required')
 fixed=dict(before);manifest={}
 for rel,hunks in parsed:
  if rel not in before:before[rel]=(prefix/rel).read_text(encoding='utf-8',errors='surrogateescape')
  fixed[rel]=rt.apply_hunks(before[rel],hunks,CANDIDATE);manifest[rel]={'hunks':len(hunks),'beforeSha256':hashlib.sha256(before[rel].encode()).hexdigest(),'fixedSha256':hashlib.sha256(fixed[rel].encode()).hexdigest()}
 negative=dict(fixed)
 for rel,hunks in parsed:
  negative[rel]=inverse(fixed[rel],hunks)
  if negative[rel]!=before[rel]:raise ValueError('Inverse differs from same-stage baseline')
 syntax={r:execute(node,fixed[r],work,timeout,True)for r in TARGETS};arms={};inst={}
 for arm,overlay in[('baseline',before),('fixed',fixed),('negative',negative)]:
  arms[arm]={}
  for mode in MODES:
   script,instrumentation=script_for(prefix,overlay,mode);inst[mode]=instrumentation;arms[arm][mode]=execute(node,script,work,timeout)
 return{'mapping':mapped,'manifest':manifest,'candidateSha256':sha(candidate),'predecessors':rows,'syntax':syntax,'arms':arms,'instrumentation':inst,'inverse':{'eachHunkMatches':1,'allTargetsEqualBaseline':True},'controlledBoundaries':['real Remote method direct call with workspaceFiles/fs authorization seams, not end-to-end gateway','real skill provider factories and actual asset files','Sharp no-execution loader and blocked Kit resolve; not native conversion','Speech real asset metadata; no model worker launch'],'passed':all(r['exitCode']==0 for r in syntax.values())and all(accepted(run,mode,arm=='fixed')for arm,modes in arms.items()for mode,run in modes.items())}

def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for k in['prefix','node','report','work-dir']:p.add_argument('--'+k,type=absolute,required=True)
 p.add_argument('--timeout',type=float,default=60);a=p.parse_args(argv);prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);report,work=a.report.resolve(),a.work_dir.resolve()
 if a.timeout<=0 or work.exists()or work.is_relative_to(prefix)or report.is_relative_to(prefix):p.error('Fresh work and absolute outputs outside prefix required')
 doc={'schema':1,'passed':False,'prefix':str(prefix),'scope':'finite four-target OH composition method/authorization/asset/loading contracts; not native conversion or Gateway integration'};h,before=fingerprint(prefix);doc['prefixBeforeSha256']=h;ib=None
 try:
  ib=inputs(node);doc['inputsBeforeSha256']=ib;v=subprocess.run([str(node),'--version'],capture_output=True,text=True,env=environment(work),timeout=10);doc['actualNodeVersion']=v.stdout.strip()
  if v.returncode or v.stdout.strip()!='v24.22.3':raise ValueError('Exact official Node24.22.3 required')
  work.mkdir(parents=True);doc['validation']=validate(prefix,node,work,a.timeout)
 except(Exception,SystemExit)as e:doc['error']=str(e)
 finally:
  h,after=fingerprint(prefix);doc.update(prefixAfterSha256=h,prefixUnchanged=before==after,changedPaths=[r for r in sorted(before.keys()|after.keys())if before.get(r)!=after.get(r)])
  try:ia=inputs(node);doc.update(inputsAfterSha256=ia,inputsUnchanged=ib is not None and ib==ia)
  except(Exception,SystemExit)as e:doc.update(inputsUnchanged=False,inputHashError=str(e))
 doc['passed']=not doc.get('error')and doc['prefixUnchanged']and doc['inputsUnchanged']and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'report':str(report)}));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
