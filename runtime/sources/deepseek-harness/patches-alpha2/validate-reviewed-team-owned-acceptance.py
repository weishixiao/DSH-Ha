"""Finite actual-prototype/owned-helper acceptance gate; not POSIX cold recovery.
Only append exports for visibility, load actual complete candidate source in
memory, and use bounded persistence/activation peers. Team retirement stays
pending and false; baseline missing helpers is capability absence, not a red
behavior result. Root runs this gate; it never edits a prefix or registry.
"""
from pathlib import Path
import argparse,hashlib,importlib.util,json,os,re,subprocess,sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent;REPO=HERE.parents[3]
TEST=HERE/'reviewed-team-owned-acceptance.test.mjs'
ORIGINAL='zzzzzzzzzz-agent-team-input-recovery.diff';REL='node_modules/@deepseek-ai/dsh-subagent/lib/index.js'
CANDIDATE_SHA='7ce040921835d5b9f16758fca11d32d9fae4288c7312a374d963e3dbe15aa34d'
EXPORTS='\nexport {ownedMessageAccepted,historicallyOwnedMessageAccepted,recoverableOwnedInput,initialMessageFromParent,recoverOwnedInput,SubagentManager};\n'
FLUSH='if (commit !== void 0) await confirmInitialMessage(activation, messageId);'
NAMES=[
 'actual submitMaterialized delays catalog and receipt until child persistence then exact owned ID acceptance',
 'actual initial commit flush false or rejection publishes no catalog and rolls back; ordinary send adds no flush',
 'actual own acceptance excludes inherited and wrong parent relay; legacy user remains accepted',
 'actual full-log fold preserves claims original object, and excludes canceled settled and terminal claims',
 'actual unpublished recovery inserts original once then flushes; repeated recovery has zero extra insert',
 'offline caller initial receipt stays non-durable and original ID; forged relay never satisfies owned restore acceptance',
 'actual recovery flush failure escapes setup boundary and cannot masquerade as successful initialization',
 'historical own parent claims survive settlement without making canceled never-claimed or inherited input acceptance',
 'actual restoreTarget permits settled parent claim without reviving it and rejects canceled never-claimed provenance']
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(n,p):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def snapshot(node,candidate):
 paths={node,candidate,TEST,Path(__file__).resolve(),REPO/'runtime/lib/rtbuild.py',HERE/'port-map.txt',REPO/'runtime/patches/series',REPO/'runtime/patches/pins.json'}
 paths.update(HERE.glob('*.py'));paths.update(HERE.rglob('*.diff'));paths.update((REPO/'runtime/patches').rglob('*.diff'));paths.update((REPO/'runtime/locks/dsh-0.2.3-alpha.2').glob('*.json'))
 return {str(p.resolve()):sha(p)for p in sorted(paths)}
def stage(chain,rt,prefix,ports,candidate):
 if sha(candidate)!=CANDIDATE_SHA:raise ValueError('Complete team candidate changed')
 overlay={};rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=overlay)
 raw=overlay.get(REL)or(prefix/REL).read_text(encoding='utf-8');parsed=rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
 if len(parsed)!=1 or parsed[0][0]!=REL or len(parsed[0][1])!=4:raise ValueError('Expected complete single subagent target/four hunks')
 fixed=rt.apply_hunks(raw,parsed[0][1],candidate.name)
 return overlay,raw,fixed,rows
def without_initial_flush(source):
 if source.count(FLUSH)!=1:raise ValueError('Initial-flush negative must uniquely match')
 return source.replace(FLUSH,'/* test-only initial persistence confirmation bypass */',1)
def without_historical_acceptance(source):
  gate='if (!historicallyOwnedMessageAccepted(source.events, source.inheritedEventCount,'
  if source.count(gate)!=1:raise ValueError('Historical restore negative must uniquely match')
  return source.replace(gate,'if (!ownedMessageAccepted(source.events, source.inheritedEventCount,',1)
def inspect(run,arm):
 text=run['stdout'];counts={}
 for key in ['tests','pass','fail','skipped','cancelled','todo']:
  rows=re.findall(r'^# '+key+r' (\d+)$',text,re.M)
  if len(rows)!=1:raise ValueError('Missing/duplicate TAP counter '+key)
  counts[key]=int(rows[0])
 expectedFailures=[] if arm=='fixed' else NAMES[:2] if arm=='withoutInitialFlush' else NAMES[-1:]
 expected={'tests':9,'pass':9-len(expectedFailures),'fail':len(expectedFailures),'skipped':0,'cancelled':0,'todo':0}
 if counts!=expected:raise ValueError('Exact finite counts differ: '+str(counts))
 if (run['exitCode']==0)!=(arm=='fixed'):raise ValueError('Unexpected process result')
 hooks=re.findall(r'^# TEAM_TARGET_HITS (\d+)$',text,re.M)
 if hooks!=['1']:raise ValueError('Actual target load hook differs')
 names=re.findall(r'^(?:not )?ok \d+ - (.+)$',text,re.M)
 if names!=NAMES:raise ValueError('Registered test identities differ')
 failed=re.findall(r'^not ok \d+ - (.+)$',text,re.M)
 if failed!=expectedFailures:raise ValueError('Negative did not hit the expected independent assertions')
 if arm!='fixed'and ('ERR_ASSERTION'not in text or 'TypeError'in text or 'SyntaxError'in text):raise ValueError('Negative is an environment/setup failure')
 if run['stderr'].strip():raise ValueError('Unexpected stderr')
 return {'counts':counts,'failedTests':failed,'targetHits':1,'passed':True}
def script_for(prefix,overlay,source):
 entries={(prefix/p).as_uri():{'source':s,'format':'commonjs'if p.endswith('.cjs')else'module'}for p,s in overlay.items()if p.endswith(('.js','.mjs','.cjs'))}
 entries[(prefix/REL).as_uri()]={'source':source+EXPORTS,'format':'module'}
 return "import{registerHooks}from'node:module';const win=process.platform==='win32';const key=u=>win?decodeURIComponent(u).toLowerCase():decodeURIComponent(u);const entries="+json.dumps(entries)+";const modules=Object.fromEntries(Object.entries(entries).map(([u,v])=>[key(u),v]));const target=key("+json.dumps((prefix/REL).as_uri())+");let hits=0;registerHooks({load(u,c,n){const k=key(u);if(Object.hasOwn(modules,k)){if(k===target)hits++;return{...modules[k],shortCircuit:true};}return n(u,c);}});process.on('exit',()=>{console.log('# TEAM_TARGET_HITS '+hits);if(hits!==1)process.exitCode=1;});await import("+json.dumps(TEST.as_uri())+");"
def execute(common,node,prefix,private,overlay,source,arm,timeout):
 env=common.clean_environment(prefix,private);env['TEAM_URL']=(prefix/REL).as_uri()
 p=subprocess.run([str(node),'--test-reporter=tap','--input-type=module','-'],input=script_for(prefix,overlay,source),encoding='utf-8',capture_output=True,cwd=private,env=env,timeout=timeout)
 run={'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'stdoutSha256':hashlib.sha256(p.stdout.encode()).hexdigest(),'stderrSha256':hashlib.sha256(p.stderr.encode()).hexdigest()};run['acceptance']=inspect(run,arm);return run
def absolute(x):
 p=Path(x)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p
def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for key in ['prefix','node','candidate','work-dir','report']:p.add_argument('--'+key,type=absolute,required=True)
 p.add_argument('--timeout',type=float,default=60);a=p.parse_args(argv);prefix,node,candidate=(v.resolve(strict=True)for v in [a.prefix,a.node,a.candidate]);work,report=a.work_dir.resolve(),a.report.resolve()
 if a.timeout<=0 or work.exists()or work.is_relative_to(prefix)or prefix.is_relative_to(work)or report.is_relative_to(prefix):p.error('Fresh external disjoint work/report required')
 inputs=snapshot(node,candidate);common=load('team_owned_common',HERE/'validate-reviewed-terminal-clock.py');beforeHash,before=common.fingerprint(prefix)
 doc={'schema':1,'scope':__doc__,'candidateSha256':sha(candidate),'inputsBefore':inputs,'prefixBeforeSha256':beforeHash,'passed':False,'baselineRole':'Unpatched missing-helper capability baseline, not executed or labeled behavioral red','teamRetirementVerified':False,'posixColdRecovery':'pending','runs':{}}
 work.mkdir(parents=True)
 try:
  probe=subprocess.run([str(node),'--version'],capture_output=True,encoding='utf-8',env=common.clean_environment(prefix,work),timeout=a.timeout);doc['nodeVersion']=probe.stdout.strip()
  if probe.returncode or doc['nodeVersion']!='v24.22.3':raise ValueError('Exact official Node24.22.3 required')
  chain=load('team_owned_chain',HERE/'list-patch-drift.py');rt=chain.load_rtbuild(REPO);ports=chain.load_ports(HERE/'port-map.txt',REPO);overlay,raw,fixed,rows=stage(chain,rt,prefix,ports,candidate)
  doc.update(predecessors=rows,mapSha256=sha(HERE/'port-map.txt'),portCount=len(ports),targetManifest={REL:{'beforeSha256':hashlib.sha256(raw.encode()).hexdigest(),'afterSha256':hashlib.sha256(fixed.encode()).hexdigest(),'hunks':4}},baselineHasOwnedHelpers='function ownedMessageAccepted('in raw)
  for arm,source in [('fixed',fixed),('withoutInitialFlush',without_initial_flush(fixed)),('withoutHistoricalAcceptance',without_historical_acceptance(fixed))]:
   private=work/arm;private.mkdir();syntax=subprocess.run([str(node),'--check','--input-type=module','-'],input=source+EXPORTS,encoding='utf-8',capture_output=True,env=common.clean_environment(prefix,private),timeout=a.timeout)
   if syntax.returncode:raise ValueError('Actual candidate syntax failure: '+syntax.stderr)
   doc['runs'][arm]=execute(common,node,prefix,private,overlay,source,arm,a.timeout)
  doc['behaviorPassed']=True
 except Exception as e:doc['error']=str(e)
 finally:
  afterHash,after=common.fingerprint(prefix);doc.update(prefixAfterSha256=afterHash,prefixUnchanged=before==after,inputsAfter=snapshot(node,candidate));doc['inputsUnchanged']=inputs==doc['inputsAfter']
 doc['passed']=not doc.get('error')and doc.get('behaviorPassed',False)and doc['prefixUnchanged']and doc['inputsUnchanged'];report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8');print('team owned finite gate',doc['passed'],doc.get('error',''));return 0 if doc['passed']else 1
if __name__=='__main__':raise SystemExit(main())
