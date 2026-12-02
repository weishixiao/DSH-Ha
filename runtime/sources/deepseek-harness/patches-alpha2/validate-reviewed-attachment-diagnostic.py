"""Finite actual attachment diagnostics; OH platform seam, not native device evidence.
Both original-before and wrapper-fixed must pass all nine public cases. Direct
known errors deliberately differ in type/cause. Registered descendant codec
source is an explicit test dependency; series ordering is never changed.
"""
from pathlib import Path
import argparse,hashlib,importlib.util,json,os,re,subprocess,sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent;REPO=HERE.parents[3]
TEST=HERE/'reviewed-attachment-diagnostic.test.mjs'
ORIGINAL='ohos-attachment-diagnostic.diff';REL='node_modules/@deepseek-ai/dsh-llm-pi-ai/lib/index.js';CODEC='node_modules/@deepseek-ai/dsh-attachment-local/lib/index.js'
CANDIDATE_SHA='bc64ba3c3031719c4f74f8c7da1657875800edeef4c4f5dba86b56cb789d5f55'
KNOWN={'missing':('ATTACHMENT_NOT_FOUND','Attachment object is missing.'),'corrupt':('ATTACHMENT_CORRUPT','Stored attachment failed integrity verification.'),'codec-unavailable':('OHOS_IMAGE_CODEC_UNAVAILABLE','鸿蒙图像组件尚未就绪；普通文件仍可上传或保存。')}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(n,p):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def snapshot(node,candidate):
 paths={node,candidate,TEST,Path(__file__).resolve(),REPO/'runtime/ohos/net/dispatcher.mjs',REPO/'runtime/lib/rtbuild.py',HERE/'port-map.txt',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json'}
 paths.update(HERE.glob('*.py'));paths.update(HERE.rglob('*.diff'));paths.update((REPO/'runtime/patches').rglob('*.diff'));paths.update((REPO/'runtime/locks/dsh-0.2.3-alpha.2').glob('*.json'))
 return {str(p.resolve()):sha(p)for p in sorted(paths)}
def stage(chain,rt,prefix,ports,candidate):
 if sha(candidate)!=CANDIDATE_SHA:raise ValueError('Diagnostic candidate differs')
 before={};rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=before)
 raw=before.get(REL)or(prefix/REL).read_text(encoding='utf-8');parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
 if len(parsed)!=1 or parsed[0][0]!=REL or len(parsed[0][1])!=2:raise ValueError('Diagnostic must contain exactly two hunks for Pi adapter')
 fixed={**before,REL:rt.apply_hunks(raw,parsed[0][1],candidate.name)};before[REL]=raw
 # The codec is later in series. Stage its real registered source separately,
 # never reorder the production series or claim this is an earlier dependency.
 codecPort=ports['ohos-image-codec.diff'];later={};codecRows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before='ohos-image-codec.diff',overlay_out=later)
 cp=rt.parse_unified_diff(codecPort.read_text(encoding='utf-8'))
 if len(cp)!=1 or cp[0][0]!=CODEC:raise ValueError('Codec target differs')
 codecSource=rt.apply_hunks(later.get(CODEC)or(prefix/CODEC).read_text(encoding='utf-8'),cp[0][1],codecPort.name)
 before[CODEC]=fixed[CODEC]=codecSource
 return before,fixed,{'predecessors':rows,'codecDependency':{'path':str(codecPort),'sha256':sha(codecPort),'sourceSha256':hashlib.sha256(codecSource.encode()).hexdigest(),'predecessors':codecRows,'role':'Explicit registered descendant codec source for finite test only; series unchanged'},'mapSha256':sha(HERE/'port-map.txt'),'portCount':len(ports),'targetBeforeSha256':hashlib.sha256(raw.encode()).hexdigest(),'targetAfterSha256':hashlib.sha256(fixed[REL].encode()).hexdigest()}
def inspect(run,arm):
 if run['exitCode']!=0:raise ValueError(arm+' process did not pass')
 out=run['stdout'];names=['tests','pass','fail','skipped','cancelled','todo'];counts={}
 for k in names:
  rows=re.findall(r'^# '+k+r' (\d+)$',out,re.M)
  if len(rows)!=1:raise ValueError('Missing/duplicate TAP counter '+k)
  counts[k]=int(rows[0])
 if counts!=dict(tests=9,**{'pass':9},fail=0,skipped=0,cancelled=0,todo=0):raise ValueError('Expected exact nine passing cases')
 hooks=re.findall(r'^# DIAGNOSTIC_HOOK (.+)$',out,re.M)
 if len(hooks)!=1 or json.loads(hooks[0])!={'hits':1,'codecHits':1}:raise ValueError('Actual diagnostic/codec target hooks differ')
 facts=[json.loads(l[2:])for l in out.splitlines()if l.startswith('# {')]
 public={}
 for damage,(code,message)in KNOWN.items():
  direct=[f for f in facts if f.get('layer')=='direct'and f.get('damage')==damage]
  failures=[f for f in facts if f.get('damage')==damage and 'failed'in f]
  recoveries=[f for f in facts if f.get('damage')==damage and 'recovered'in f]
  if len(direct)!=1 or len(failures)!=1 or len(recoveries)!=1:raise ValueError('Missing/duplicate known diagnostics')
  f=failures[0];public[damage]=f['failed']['data']['reason']['error']
  if public[damage]!={'code':code,'message':message}or f['requests']!=0:raise ValueError('Public known code/message or zero-image-POST differs')
  d=direct[0]
  if (d['code'],d['message'],d['name'])!=(code,message,'LlmError'if arm=='fixed'else'AttachmentError'):raise ValueError('Direct wrapper boundary differs')
  if arm=='fixed'and d.get('causeName')!='AttachmentError':raise ValueError('Original AttachmentError cause missing')
  if recoveries[0]['requestCount']!=1 or recoveries[0]['recovered']['data']['reason']['kind']!='completed':raise ValueError('Same-session text recovery differs')
 return {'counts':counts,'publicKnown':public,'directType':'LlmError(cause=AttachmentError)'if arm=='fixed'else'AttachmentError'}
def execute(common,node,prefix,work,overlay,arm,timeout):
 modules={(prefix/p).as_uri():{'source':s,'format':'commonjs'if p.endswith('.cjs')else'module'}for p,s in overlay.items()if p.endswith(('.js','.mjs','.cjs'))}
 # URL case folding is Windows-only, and next() supplies all other original bytes.
 script="import{registerHooks}from'node:module';const key=u=>process.platform==='win32'?decodeURIComponent(u).toLowerCase():decodeURIComponent(u);const entries="+json.dumps(modules)+";const modules=Object.fromEntries(Object.entries(entries).map(([u,v])=>[key(u),v]));const targets="+json.dumps([(prefix/REL).as_uri(),(prefix/CODEC).as_uri()])+".map(key);let hits=0,codecHits=0;registerHooks({load(u,c,n){const k=key(u);if(Object.hasOwn(modules,k)){if(k===targets[0])hits++;if(k===targets[1])codecHits++;return{...modules[k],shortCircuit:true};}return n(u,c);}});process.on('exit',()=>{console.log('# DIAGNOSTIC_HOOK '+JSON.stringify({hits,codecHits}));if(hits!==1||codecHits!==1)process.exitCode=1;});await import("+json.dumps(TEST.as_uri())+");"
 # Cache the true host platform before the fixture activates its OH JS seam.
 script=script.replace("const key=u=>process.platform==='win32'?", "const hostWindows=process.platform==='win32';const key=u=>hostWindows?")
 env=common.clean_environment(prefix,work);env.update(DIAGNOSTIC_ARM=arm,DSH_ATTACHMENT_DISPATCHER_MODULE=str(REPO/'runtime/ohos/net/dispatcher.mjs'))
 p=subprocess.run([str(node),'--test-reporter=tap','--input-type=module','-'],input=script,encoding='utf-8',capture_output=True,cwd=work,env=env,timeout=timeout)
 run={'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'stdoutSha256':hashlib.sha256(p.stdout.encode()).hexdigest(),'stderrSha256':hashlib.sha256(p.stderr.encode()).hexdigest()};run['acceptance']=inspect(run,arm);return run
def absolute(x):
 p=Path(x)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p
def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for name in ['prefix','node','candidate','work-dir','report']:p.add_argument('--'+name,type=absolute,required=True)
 p.add_argument('--timeout',type=float,default=120);a=p.parse_args(argv);prefix,node,candidate=(x.resolve(strict=True)for x in [a.prefix,a.node,a.candidate]);work,report=a.work_dir.resolve(),a.report.resolve()
 if a.timeout<=0 or work.exists()or work.is_relative_to(prefix)or prefix.is_relative_to(work)or report.is_relative_to(prefix):p.error('Fresh external work/report required')
 inputs=snapshot(node,candidate);common=load('attachment_common',HERE/'validate-reviewed-terminal-clock.py');beforeHash,before=common.fingerprint(prefix);doc={'scope':__doc__,'passed':False,'inputsBefore':inputs,'prefixBeforeSha256':beforeHash,'candidateSha256':sha(candidate),'runs':{}}
 work.mkdir(parents=True)
 try:
  v=subprocess.run([str(node),'--version'],encoding='utf-8',capture_output=True,env=common.clean_environment(prefix,work),timeout=a.timeout);doc['nodeVersion']=v.stdout.strip()
  if v.returncode or doc['nodeVersion']!='v24.22.3':raise ValueError('Exact Node24.22.3 required')
  chain=load('attachment_chain',HERE/'list-patch-drift.py');rt=chain.load_rtbuild(REPO);ports=chain.load_ports(HERE/'port-map.txt',REPO);b,f,provenance=stage(chain,rt,prefix,ports,candidate);doc.update(provenance)
  for arm,overlay in [('before',b),('fixed',f)]:
   private=work/arm;private.mkdir();doc['runs'][arm]=execute(common,node,prefix,private,overlay,arm,a.timeout)
  doc['publicBeforeFixedEquivalent']=doc['runs']['before']['acceptance']['publicKnown']==doc['runs']['fixed']['acceptance']['publicKnown'];doc['behaviorPassed']=doc['publicBeforeFixedEquivalent']
 except Exception as e:doc['error']=str(e)
 finally:
  afterHash,after=common.fingerprint(prefix);doc.update(prefixAfterSha256=afterHash,prefixUnchanged=before==after,inputsAfter=snapshot(node,candidate));doc['inputsUnchanged']=inputs==doc['inputsAfter']
 doc['passed']=not doc.get('error')and doc.get('behaviorPassed',False)and doc['prefixUnchanged']and doc['inputsUnchanged'];report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,ensure_ascii=True,indent=2)+'\n',encoding='utf-8');print('attachment diagnostic',doc['passed'],doc.get('error',''));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
