#!/usr/bin/env python3
"""Explicit manual alpha.2 Linux experiment. No formal pin update or release.

Run from a clean Linux checkout. All generated inputs/pins/source view live in a
new external work directory. Exit 3 means exact iOS review inputs are missing;
exit 1 means a real stage failed. No artifact is called a final runtime on either.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

FIXTURES={'composition-alpha2.json':'194d4294008124153dac088cd784cdd15bb702b24e26f1cb76beccea8a10741b',
          'ohos-dynamic-omissions.json':'6ff0ffd7cd7e73f0336b6d17bbc1e8dc58ba2dbd432f0398bedb0496990fc6aa'}
VERSION='0.2.3-alpha.2'
# Approved Git blob (LF) identities, not hashes discovered from the host checkout.
LINUX_LOCKS={'dshLockSha256':'aef7b5b4ab6725496de093a6416000b6bbfdc7b7c0eb302ba2ce24510b35c821',
             'processLockSha256':'5a815fc00cafc62fca834fe3e2abf6792bd3263c1a386cb2948d6a4063ed8f30'}
class ReviewPending(Exception):pass

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def save(path,data):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(data,indent=2,sort_keys=True)+'\n',encoding='utf-8')
def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def safe_relative(value):
 p=Path(value)
 if p.is_absolute() or value.startswith(('/', '\\')) or ':' in value or '..' in p.parts:raise ValueError('Unsafe repository path: '+value)
 return p

def reviewed_fixtures(directory):
 for name,digest in FIXTURES.items():
  if sha(directory/name)!=digest:raise ValueError('Reviewed experiment fixture changed: '+name)
 config=load(directory/'composition-alpha2.json')
 if (config['dshVersion'],config['nodeVersion'],config['installation']['npmVersion'])!=(VERSION,'24.22.3','11.20.0'):raise ValueError('Experiment versions changed')
 return config

def registry_lock_only(path):
 document=load(path)
 for name,row in document.get('packages',{}).items():
  if name and (row.get('link') or str(row.get('resolved','')).startswith(('file:','link:','workspace:'))):raise ValueError('Unreviewed local/link lock node: '+name)
 return document

def map_candidates(repo):
 here=repo/'runtime/sources/deepseek-harness/patches-alpha2';rows={}
 for line in (here/'port-map.txt').read_text(encoding='utf-8-sig').splitlines():
  line=line.strip()
  if not line or line.startswith('#'):continue
  if line.count('=')!=1:raise ValueError('Invalid map')
  original,candidate=line.split('=');safe_relative(original);safe_relative(candidate)
  if Path(original).name!=original or Path(candidate).name!=candidate or original in rows:raise ValueError('Invalid map basename')
  rows[original]=here/candidate
 if len(rows)!=103:raise ValueError('Reviewed experiment expects exactly 103 explicit ports')
 return rows

def install_patch_view(repo,external):
 source=repo/'runtime/patches';external.mkdir()
 for path in source.iterdir():
  if path.is_file():shutil.copy2(path,external/path.name)
 series=[line.strip() for line in (source/'series').read_text().splitlines() if line.strip() and not line.startswith('#')]
 if len(series)!=266 or len(set(series))!=266:raise ValueError('Expected original 266 series entries')
 mapping=map_candidates(repo);provenance=[]
 for original,candidate in mapping.items():
  if original not in series:raise ValueError('Map original absent from series')
  before=sha(external/original);shutil.copyfile(candidate,external/original)
  provenance.append({'original':original,'rootOriginalSha256':before,'candidate':candidate.relative_to(repo).as_posix(),'candidateSha256':sha(candidate),'externalSha256':sha(external/original)})
 if load(source/'pins.json')['targetSets']!=load(external/'pins.json')['targetSets']:raise ValueError('Target set changed')
 return provenance

def experiment_contract(config):
 result=json.loads(json.dumps(config))
 arguments=result['installation']['arguments']
 if any(a.startswith('--bin-links') for a in arguments):raise ValueError('Reviewed contract already declares bin-links; re-review recipe')
 arguments.append('--bin-links=false')
 result.update(LINUX_LOCKS)
 return result

def contract_recipe_change(original,derived,contract):
 return {'scope':'experiment only; formal contract unchanged','reviewedSourceSha256':FIXTURES['composition-alpha2.json'],'experimentContractSha256':sha(contract),'delta':{'installation.arguments.append':'--bin-links=false',**{key:{'before':original[key],'after':derived[key]} for key in LINUX_LOCKS}}}

def verify_contract_locks(repo,config):
 if sha(repo/'runtime/locks'/('dsh-'+VERSION)/'package-lock.json')!=config['dshLockSha256'] or sha(repo/'runtime/ohos/process/package-lock.json')!=config['processLockSha256']:raise ValueError('Contract lock identity differs')

def tracked_snapshot(repo,names):return {name:sha(repo/safe_relative(name)) for name in names}

class Experiment:
 def __init__(self,a):
  self.a=a;self.repo=a.repo.resolve(strict=True);self.work=a.work.resolve();self.logs=self.work/'logs';self.steps=[];self.current='preflight';self.env={k:v for k,v in os.environ.items() if k in ('PATH','HOME','LANG','LC_ALL','TZ','TMPDIR','RUNNER_TEMP')};self.env['PATH']=str(a.node.parent)+os.pathsep+self.env.get('PATH','');self.env['PYTHONDONTWRITEBYTECODE']='1';self.env['PYTHONUTF8']='1';self.input_names=[];self.source_before=None;self.allocated=False
 def state(self,**extra):save(self.work/'status.json',{'stage':self.current,'updatedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'steps':self.steps,**extra})
 def command(self,name,args,cwd=None,allow_failure=False):
  self.current=name;self.state(passed=False)
  argv=list(map(str,args));out=self.logs/(name+'.stdout');err=self.logs/(name+'.stderr')
  with out.open('wb') as stdout,err.open('wb') as stderr:r=subprocess.run(argv,cwd=cwd or self.view,env=self.env,stdout=stdout,stderr=stderr)
  self.steps.append({'stage':name,'argv':argv,'cwd':str(cwd or self.view),'exitCode':r.returncode,'stdout':str(out),'stderr':str(err)});self.state(passed=False)
  if r.returncode and not allow_failure:raise RuntimeError(name+' exited '+str(r.returncode))
  return out,r.returncode
 def npm_install(self,name,prefix,lockdir,args):
  registry_lock_only(lockdir/'package-lock.json')
  prefix.mkdir(parents=True)
  for n in ('package.json','package-lock.json'):shutil.copyfile(lockdir/n,prefix/n)
  self.command(name,[self.a.npm,*args,'--cache',self.work/'npm-cache'],prefix)
 def run(self):
  if sys.platform!='linux':raise ValueError('This actual experiment requires Linux; Windows dry-run is not a compose result')
  if self.work.exists() or self.work.is_relative_to(self.repo) or self.repo.is_relative_to(self.work):raise ValueError('Fresh external work required')
  self.logs.mkdir(parents=True);self.allocated=True;self.view=self.work/'source';self.state(passed=False)
  if subprocess.check_output(['git','status','--porcelain'],cwd=self.repo).strip():raise ValueError('Clean tracked checkout required')
  names=subprocess.check_output(['git','ls-files','-z'],cwd=self.repo).decode().split('\0');names=[n for n in names if n]
  self.input_names=names;self.source_before=tracked_snapshot(self.repo,names);self.view.mkdir()
  for n in names:
   source=self.repo/safe_relative(n);dest=self.view/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
  config=reviewed_fixtures(self.a.fixtures.resolve(strict=True));save(self.work/'root-inputs.json',{'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=self.repo).decode().strip(),'files':self.source_before,'runnerSha256':sha(__file__),'nodeSha256':sha(self.a.node),'npmSha256':sha(self.a.npm),'fixtures':FIXTURES})
  out,_=self.command('node-version',[self.a.node,'--version']);assert out.read_text().strip()=='v24.22.3'
  out,_=self.command('npm-version',[self.a.npm,'--version']);assert out.read_text().strip()=='11.20.0'
  contract=self.work/'composition-alpha2.json';original=config;config=experiment_contract(original);save(contract,config);save(self.work/'contract-recipe-change.json',contract_recipe_change(original,config,contract))
  omission=self.view/'runtime/ohos/package/dynamic-omissions.json';before=sha(omission);shutil.copyfile(self.a.fixtures/'ohos-dynamic-omissions.json',omission);save(self.work/'isolated-source-edits.json',{'scope':'experimental source view only','file':str(omission),'rootBeforeSha256':before,'stageAfterSha256':sha(omission),'approvedFixtureSha256':FIXTURES['ohos-dynamic-omissions.json']})
  lock=self.view/'runtime/locks'/('dsh-'+VERSION)
  verify_contract_locks(self.view,config)
  pristine=self.work/'pristine';self.npm_install('pristine-npm-ci',pristine,lock,config['installation']['arguments'])
  registry=self.work/'office-retirement.json';self.command('record-retirement',[sys.executable,'-I','-B',self.view/'runtime/sources/deepseek-harness/patches-alpha2/record-office-retirement-candidate.py','--prefix',pristine,'--node',self.a.node,'--work-dir',self.work/'retirement-work','--evidence-out',registry])
  external=self.work/'patches';save(self.work/'patch-mapping.json',install_patch_view(self.view,external))
  common=[sys.executable,'-I','-B',self.view/'runtime/lib/rtbuild.py','patch-dsh','--patches',external,'--pins',external/'pins.json','--dsh-version',VERSION,'--target','ohos','--retirement-registry',registry,'--retirement-prefix',pristine]
  for stage,record in [('record',True),('verify',False)]:
   prefix=self.work/(stage+'-prefix');shutil.copytree(pristine,prefix)
   self.command(stage+'-263',[*common,'--prefix',prefix,'--out',self.work/(stage+'-patches.json'),'--target-report',self.work/(stage+'-target.json'),*(['--record'] if record else [])])
   if len(load(self.work/(stage+'-patches.json')))!=263:raise ValueError('Expected exactly 263 actual selected patches')
  external_before={p.name:sha(p) for p in external.iterdir() if p.is_file()};save(self.work/'external-patch-inputs.json',external_before)
  prepared=self.work/'prepared';pair=['--patches-dir',external,'--patch-pins',external/'pins.json','--retirement-registry',registry,'--retirement-prefix',pristine]
  self.command('prepare-real-inputs',[sys.executable,'-I','-B',self.view/'runtime/ohos/package/prepare-inputs.py','--target','ohos','--contract',contract,'--node',self.a.node,'--npm',self.a.npm,'--cache',self.work/'npm-cache','--out',prepared,*pair])
  if not (prepared/'prepared-inputs.json').is_file():raise ValueError('Real preparation receipt absent')
  tools=self.work/'build-tools';self.npm_install('build-tools-npm-ci',tools,self.view/'runtime/ohos/node/build-tools',['ci','--ignore-scripts','--no-audit','--no-fund'])
  process=self.view/'runtime/ohos/process';self.npm_install('regex-process-npm-ci',process/'experiment-dependencies',process,config['installation']['arguments'])
  # RE2 resolves dependencies next to its own source. Ordinary copy, never links.
  shutil.copytree(process/'experiment-dependencies/node_modules',process/'node_modules')
  self.command('build-regex',[self.a.node,process/'build-rg-regex.mjs',tools])
  self.command('build-just-bash',[sys.executable,'-I','-B',process/'build-just-bash.py','--package',prepared/'process/node_modules/just-bash','--out',self.work/'just-bash-proof'])
  self.current='PREPARED';self.state(passed=False,meaning='real prepared-inputs receipt exists; composition not yet complete')
  shared=self.work/'shared';self.command('shared-compose',[sys.executable,'-I','-B',self.view/'runtime/ohos/package/compose-runtime.py','--target','ohos','--contract',contract,'--node',self.a.node,'--dsh-prefix',prepared/'dsh','--process-prefix',prepared/'process','--target-report',prepared/'target-report.json','--prepared-inputs',prepared/'prepared-inputs.json','--regex-artifact',process/'build/re2js-unicode.mjs','--esbuild-prefix',tools,'--imports-report',self.work/'shared-imports.json','--runtime-core',self.view/'app/ohos/entry/src/main/ets/runtime/RuntimeCore.ets','--out',shared,'--keep-expanded',*pair])
  if external_before!={p.name:sha(p) for p in external.iterdir() if p.is_file()}:raise ValueError('External patch identity changed')
  expanded=shared/'expanded/dsh-runtime'
  if self.a.ios_omissions is None:
   self.command('ios-review-specialize',[sys.executable,'-I','-B',self.view/'tooling/ios/specialize-runtime.py','--expanded',expanded,'--out',self.work/'ios-review-only'])
   review=self.work/'ios-review-only/expanded/dsh-runtime/files';save(self.work/'ios-review-importers.json',{'scope':'review-only, not final runtime','files':{p.relative_to(review).as_posix():{'sha256':sha(p),'size':p.stat().st_size} for p in review.rglob('*') if p.is_file()}})
   empty=self.work/'no-ios-omissions.json';save(empty,[])
   self.command('ios-review-audit',[self.a.node,'--experimental-import-meta-resolve',self.view/'runtime/ohos/package/audit-imports.mjs',review,tools,empty,self.work/'ios-review-audit.json'],allow_failure=True)
   self.current='ios-review-inputs';raise ReviewPending('Exact reviewed final iOS omissions absent; inspect review-only importer inventory and original audit report. No allowlist was generated.')
  if self.a.ios_omissions_sha is None or sha(self.a.ios_omissions)!=self.a.ios_omissions_sha:raise ValueError('Exact approved iOS omissions SHA required')
  final=self.work/'ios-final';self.command('ios-compose-audited',[sys.executable,'-I','-B',self.view/'tooling/ios/compose-alpha2.py','--expanded',expanded,'--out',final,'--node',self.a.node,'--esbuild-prefix',tools,'--dynamic-omissions',self.a.ios_omissions])
  self.command('final-ios-import-audit',[self.a.node,'--experimental-import-meta-resolve',self.view/'runtime/ohos/package/audit-imports.mjs',final/'expanded/dsh-runtime/files',tools,self.a.ios_omissions,self.work/'final-ios-imports.json'])
  if tracked_snapshot(self.repo,names)!=self.source_before:raise ValueError('Original checkout identity changed during experiment')
  self.current='completed';self.state(passed=True,scope='Linux composition experiment only, not native ABI/HAP/iOS-device release',iosReportSha256=sha(final/'ios-report.json'),finalAuditSha256=sha(self.work/'final-ios-imports.json'))

def main():
 p=argparse.ArgumentParser(description=__doc__)
 for name in ('repo','work','node','npm'):p.add_argument('--'+name,type=Path,required=True)
 p.add_argument('--fixtures',type=Path,default=Path(__file__).with_name('fixtures'))
 p.add_argument('--ios-omissions',type=Path);p.add_argument('--ios-omissions-sha')
 a=p.parse_args();a.node=a.node.resolve(strict=True);a.npm=a.npm.resolve(strict=True);a.fixtures=a.fixtures.resolve(strict=True)
 e=Experiment(a)
 try:
  e.run();code=0
 except ReviewPending as error:e.state(passed=False,reviewPending=True,error=str(error));code=3
 except Exception as error:
  if e.allocated:e.state(passed=False,error=repr(error))
  print(str(error),file=sys.stderr);code=1
 if e.source_before is not None:
  after=tracked_snapshot(e.repo,e.input_names)
  view_inputs=tracked_snapshot(e.view,e.input_names)
  save(e.work/'source-identity-after.json',{'rootBefore':e.source_before,'rootAfter':after,'rootUnchanged':after==e.source_before,'isolatedSourceAfter':view_inputs,'isolatedChanges':[n for n in e.input_names if e.source_before[n]!=view_inputs[n]]})
  if after!=e.source_before:e.state(passed=False,error='Original checkout changed during experiment');code=1
 return code
if __name__=='__main__':raise SystemExit(main())
