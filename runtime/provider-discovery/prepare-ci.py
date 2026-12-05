#!/usr/bin/env python3
"""Prepare portable provider generation evidence from repository-owned inputs.

Writes exclusively to a fresh external work directory. Input prefix/repository
remain unchanged. No junction/hardlink, package scripts or ambient npm config.
The two fresh source trees each generate host/remote declarations and browser;
outputs must match each other AND reviewed full hashes. Not a CI-green claim.
"""
import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
GENERATED={
 'typert.host.js':'a2f87ca58c2615c50b38cf25bd27304dd16b6d1a94399b87c34dc489a4499ce0',
 'typert.host.d.ts':'5e2d26ee86d0fe170dac8cd3f5854e67bdea334c57f40a5766ace57b8304c17d',
 'typert.remote-client.js':'e20adf718060134223d1b1438ced1c34a6c9cdd6dc48a8e7a2bc2536eb70bcce',
 'typert.remote-client.d.ts':'2d1f5fa5fa358957f4315a2889984a83dc624d5d2e582464aa469f53b50bee42',
 'remotes-client.js':'5269e909acaf69594df11ba20e5c29f05bb818931aaa483a7fb6b44fec96fc7a',
}
PATCHED={
 'packages/llm/llm/src/index.ts':'7f9a6880c9a80d97baa3317a0f84eecb20feefb5eabb23b425b86e1138a5b996',
 'packages/llm/llm/src/types.ts':'15edaa4272ca07e866fc4228a5b757e742cda5c554b22ce29f92a133520773a9',
 'packages/llm/llm-pi-ai/src/discovery.ts':'806b7139a98cac249d447265ac8875b4545a222c1b08a6fbab11a91b5d8db892',
}
TOOLS={'@deepseek-ai/dsh-typert-generator':'0.2.3-alpha.2','typescript':'6.0.3','tsdown':'0.22.2','rolldown':'1.1.1','lightningcss':'1.33.0'}


def sha(raw):return hashlib.sha256(raw).hexdigest()


def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def environment(work):
 keep={'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','LANG','LC_ALL'}
 env={k:v for k,v in os.environ.items() if k.upper() in keep}
 temp=work/'temp';temp.mkdir(exist_ok=True)
 env.update(TEMP=str(temp),TMP=str(temp),TMPDIR=str(temp),HOME=str(work),USERPROFILE=str(work))
 return env


def assemble_archive(directory,manifest):
 chunks=[]
 for row in manifest['parts']:
  path=directory/row['file']
  if path.parent.resolve()!=directory.resolve():raise ValueError('Source part escapes repository directory')
  raw=path.read_bytes()
  if len(raw)!=row['size'] or sha(raw)!=row['sha256']:raise ValueError('Source part identity mismatch: '+row['file'])
  chunks.append(raw)
 raw=b''.join(chunks)
 if sha(raw)!=manifest['sha256']:raise ValueError('Combined source archive mismatch')
 return raw


def extract_source(raw,destination):
 """Reject links/special files/path escape; don't use unsafe tar extractall."""
 with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as archive:
  members=archive.getmembers()
  file_names=[m.name.removeprefix('./') for m in members if m.isfile()]
  nested=not any(n.startswith('packages/') for n in file_names)
  for item in members:
   name=item.name.removeprefix('./')
   if nested:name=name.split('/',1)[1] if '/' in name else ''
   if not name:continue
   target=(destination/name).resolve()
   if not target.is_relative_to(destination.resolve()):raise ValueError('Archive path escape')
   if item.isdir():target.mkdir(parents=True,exist_ok=True)
   elif item.isfile():
    target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(archive.extractfile(item).read())
   else:raise ValueError('Source archive links/special entries are not accepted: '+item.name)


def copy_modules(source,destination):
 """Copy package bytes, omit npm executable links, never create new links."""
 destination.mkdir(parents=True,exist_ok=True)
 for row in source.iterdir():
  if row.name=='.bin':continue
  if row.is_symlink() or row.is_junction():raise ValueError('Dependency package link not allowed: '+str(row))
  target=destination/row.name
  if row.is_dir():
   for root,dirs,files in os.walk(row,followlinks=False):
    for name in dirs+files:
     item=Path(root)/name
     if name!='.bin' and (item.is_symlink() or item.is_junction()):raise ValueError('Nested dependency link not allowed: '+str(item))
    dirs[:]=[name for name in dirs if name!='.bin']
   shutil.copytree(row,target,dirs_exist_ok=True,symlinks=False,ignore=shutil.ignore_patterns('.bin'))
  else:shutil.copyfile(row,target)


def run(argv,cwd,env,logdir,label,timeout=900):
 p=subprocess.run([str(x) for x in argv],cwd=cwd,env=env,capture_output=True,encoding='utf-8',errors='replace',timeout=timeout)
 (logdir/(label+'.stdout')).write_text(p.stdout,encoding='utf-8');(logdir/(label+'.stderr')).write_text(p.stderr,encoding='utf-8')
 record={'argv':[str(x) for x in argv],'cwd':str(cwd),'exitCode':p.returncode,'stdout':label+'.stdout','stderr':label+'.stderr'}
 if p.returncode:raise RuntimeError(label+' failed; inspect '+str(logdir/(label+'.stderr')))
 return record,p.stdout


def fileset(root):
 return {p.relative_to(root).as_posix():sha(p.read_bytes()) for p in sorted(root.rglob('*')) if p.is_file() and '.bin' not in p.parts}


def recipe_snapshot():
 paths={p.name:p for p in HERE.iterdir() if p.is_file()}
 paths.update({'tools/'+name:HERE/'tools'/name for name in ('package.json','package-lock.json')})
 return {name:sha(path.read_bytes()) for name,path in sorted(paths.items())}


def prepare(repo,prefix,node,npm,work):
 source_dir=repo/'runtime/sources/deepseek-harness';manifest=json.loads((source_dir/'source.json').read_text(encoding='utf-8'))
 if manifest['version']!='0.2.3-alpha.2':raise ValueError('This recipe requires reviewed alpha.2 source')
 common=load(repo/'runtime/sources/deepseek-harness/patches-alpha2/validate-reviewed-terminal.py','provider_ci_common')
 prefix_before,before_files=common.fingerprint(prefix)
 input_paths=[source_dir/'source.json',repo/'runtime/provider-discovery/source.patch',repo/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json',
  repo/'runtime/sources/deepseek-harness/patches-alpha2/provider-discovery-headers-alpha2-candidate-v3.diff',
  repo/'runtime/sources/deepseek-harness/patches-alpha2/validate-reviewed-provider-discovery.py',
  repo/'runtime/sources/deepseek-harness/patches-alpha2/reviewed-provider-discovery.test.mjs',
  repo/'runtime/sources/deepseek-harness/patches-alpha2/validate-reviewed-terminal.py',repo/'runtime/lib/rtbuild.py']
 # The actual recipe will live under repo when adopted. During private review,
 # bind proposed files by work-relative receipt hashes below, never a host path.
 repo_inputs={p.relative_to(repo).as_posix():sha(p.read_bytes()) for p in input_paths}
 recipe_inputs=recipe_snapshot()
 executables_before={'nodeSha256':sha(node.read_bytes()),'npmCliSha256':sha(npm.read_bytes())}
 raw=assemble_archive(source_dir,manifest)
 logs=work/'logs';logs.mkdir();env=environment(work);commands=[]
 version,out=run([node,'--version'],work,env,logs,'node-version',20);node_version=out.strip()
 if node_version not in ('v24.22.3','v26.13.1'):raise ValueError('Use exact reviewed Node 24.22.3 or 26.13.1 for deterministic receipt')
 commands.append(version)
 npm_version,npm_out=run([node,npm,'--version'],work,env,logs,'npm-version',20);commands.append(npm_version)
 tools=work/'tools';tools.mkdir()
 for name in ('package.json','package-lock.json'):shutil.copyfile(HERE/'tools'/name,tools/name)
 empty=work/'empty.npmrc';empty.write_text('')
 empty_global=work/'empty-global.npmrc';empty_global.write_text('')
 command,_=run([node,npm,'ci','--ignore-scripts','--include=optional','--no-audit','--no-fund','--registry=https://registry.npmjs.org','--userconfig='+str(empty),'--globalconfig='+str(empty_global),'--cache='+str(work/'npm-cache')],tools,env,logs,'tools-npm-ci')
 commands.append(command)
 versions={name:json.loads((tools/'node_modules'/name/'package.json').read_text())['version'] for name in TOOLS}
 if versions!=TOOLS:raise ValueError('Tool versions differ from pinned recipe')
 rt=load(repo/'runtime/lib/rtbuild.py','provider_ci_rt');patch=(repo/'runtime/provider-discovery/source.patch').read_text(encoding='utf-8')
 outputs={};sources={};pristine={}
 for label in ('repro-a','repro-b'):
  base=work/label;base.mkdir();src=base/'src';src.mkdir();extract_source(raw,src)
  for relative,hunks in rt.parse_unified_diff(patch):
   p=src/relative;old=p.read_text(encoding='utf-8');pristine.setdefault(relative,sha(p.read_bytes()));new=rt.apply_hunks(old,hunks,'provider alpha2 source patch')
   if sha(new.encode())!=PATCHED[relative]:raise ValueError('Patched source full hash mismatch')
   p.write_text(new,encoding='utf-8',newline='\n')
  # Workspace type resolution needs runtime package declarations AND generation
  # dependencies. Full ordinary copies keep source parent resolution deterministic.
  copy_modules(prefix/'node_modules',base/'node_modules');copy_modules(tools/'node_modules',base/'node_modules')
  out=base/'out';out.mkdir()
  cmd,stdout=run([node,HERE/'generate-host-remote.mjs',src,tools,out],base,env,logs,label+'-host');commands.append(cmd)
  cmd,_=run([node,HERE/'generate-browser.mjs',src,prefix,tools,out,out/'typert.remote-client.js'],base,env,logs,label+'-browser');commands.append(cmd)
  hashes={f:sha((out/f).read_bytes()) for f in GENERATED}
  if hashes!=GENERATED:raise ValueError('Reviewed generated output identity mismatch: '+label)
  outputs[label]=hashes;sources[label]={r:sha((src/r).read_bytes()) for r in PATCHED}
 if outputs['repro-a']!=outputs['repro-b']:raise ValueError('Fresh reproductions differ')
 # Compatibility layout for the already-reviewed read-only behavior gate. Paths
 # are computed from this work directory, never copied from an operator machine.
 generation=work/'generation';generation.mkdir();(generation/'alpha2-src.tar.gz').write_bytes(raw)
 shutil.copyfile(HERE/'generate-host-remote.mjs',generation/'gen-host-remote.mjs');shutil.copyfile(HERE/'generate-browser.mjs',generation/'gen-browser.mjs')
 generated=generation/'alpha2-candidates/gen-host-remote-out';generated.mkdir(parents=True)
 for f in GENERATED:
  if f!='remotes-client.js':shutil.copyfile(work/'repro-a/out'/f,generated/f)
 browser=generation/'alpha2-candidates/pd-browser-gen-out';browser.mkdir();shutil.copyfile(work/'repro-a/out/remotes-client.js',browser/'remotes-client.js')
 host_stdout=(logs/'repro-a-host.stdout').read_text(encoding='utf-8');(generation/'generation-real-stdout.txt').write_text(host_stdout,encoding='utf-8')
 # The gate receives work/tools directly; the source parent has its independent
 # merged full-copy tools, so generation and validation resolve no links.
 (generation/'GEN-EVIDENCE.json').write_text(json.dumps({'generated_files':{f:{'sha256':d} for f,d in GENERATED.items() if f!='remotes-client.js'},'pristine_ts_inputs':pristine,'patched_ts_inputs':{r:{'sha256':d} for r,d in PATCHED.items()},'generation_stdout_real':host_stdout,'generation_stdout_captured_from':'../logs/repro-a-host.stdout','generation_exit':0,'node':node_version,'generator':'@deepseek-ai/dsh-typert-generator@0.2.3-alpha.2'},indent=2)+'\n')
 candidate=repo/'runtime/sources/deepseek-harness/patches-alpha2/provider-discovery-headers-alpha2-candidate-v3.diff'
 rows=[]
 for relative,hunks in rt.parse_unified_diff(candidate.read_text(encoding='utf-8')):
  before=(prefix/relative).read_text(encoding='utf-8');after=rt.apply_hunks(before,hunks,'receipt candidate')
  rows.append({'path':relative,'before_sha256':sha(before.encode()),'after_sha256':sha(after.encode())})
 if len(rows)!=9:raise ValueError('Candidate does not contain nine complete targets')
 (generation/'alpha2-candidates/candidate-manifest-v2.json').write_text(json.dumps(rows,indent=2)+'\n')
 prefix_after,after_files=common.fingerprint(prefix)
 if before_files!=after_files:raise ValueError('Readonly source prefix changed')
 if repo_inputs!={r:sha((repo/r).read_bytes()) for r in repo_inputs}:raise ValueError('Recipe input drift')
 recipe_after=recipe_snapshot()
 executables_after={'nodeSha256':sha(node.read_bytes()),'npmCliSha256':sha(npm.read_bytes())}
 if recipe_inputs!=recipe_after or executables_before!=executables_after:raise ValueError('Generator recipe or executable changed during preparation')
 receipt={'schema':2,'scope':'Two fresh source generations with frozen hash identity, no runtime behavior claim','passed':True,
  'node':{'version':node_version,'sha256':sha(node.read_bytes())},'source':{'repositoryManifest':'runtime/sources/deepseek-harness/source.json','archiveSha256':manifest['sha256'],'patchedSha256':PATCHED},
  'tools':{'versions':versions,'lockSha256':sha((tools/'package-lock.json').read_bytes())},'outputs':outputs,'commands':commands,
  'prefixBeforeSha256':prefix_before,'prefixAfterSha256':prefix_after,'prefixUnchanged':True,'recipeInputs':repo_inputs,'generatorRecipeInputs':recipe_inputs,
  'generatorRecipeInputsAfter':recipe_after,'generatorRecipeUnchanged':True,'executablesBefore':executables_before,'executablesAfter':executables_after,
  'npm':{'version':npm_out.strip(),'cliSha256':executables_before['npmCliSha256']},
  'paths':{'generationWork':'generation','generationSource':'repro-a/src','generationTools':'tools'},
  'files':fileset(generation)}
 # Bind all generated evidence and actual tools/source type graph independently
 # of source directory names and archive paths in a relocated CI workspace.
 for label in ('repro-a','repro-b'):
  for name in GENERATED:
   path=work/label/'out'/name
   receipt['files'][path.relative_to(work).as_posix()]=sha(path.read_bytes())
  for p in sorted((work/label/'src').rglob('*')):
   if p.is_file() and (p.suffix=='.ts' or p.name in ('package.json','tsconfig.json')):receipt['files'][p.relative_to(work).as_posix()]=sha(p.read_bytes())
 receipt['files']={('generation/'+r if not r.startswith(('repro-a/','repro-b/')) else r):d for r,d in receipt['files'].items()}
 for label in ('repro-a','repro-b'):
  for relative,digest in fileset(work/label/'node_modules').items():
   receipt['files'][label+'/node_modules/'+relative]=digest
 for p in sorted(logs.iterdir()):receipt['files'][p.relative_to(work).as_posix()]=sha(p.read_bytes())
 for p in sorted(tools.rglob('*')):
  if p.is_file() and '.bin' not in p.parts:receipt['files'][p.relative_to(work).as_posix()]=sha(p.read_bytes())
 return receipt


def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ('repo','prefix','node','npm-cli','work'):parser.add_argument('--'+name,type=absolute,required=True)
 args=parser.parse_args(argv);repo,prefix,node,npm=(p.resolve(strict=True) for p in (args.repo,args.prefix,args.node,args.npm_cli));work=args.work.resolve()
 if work.exists() or work.is_relative_to(repo) or work.is_relative_to(prefix):parser.error('--work must be fresh and outside repository/prefix')
 work.mkdir(parents=True);receipt={'schema':1,'passed':False}
 try:receipt=prepare(repo,prefix,node,npm,work)
 except (Exception,SystemExit) as error:receipt['error']=str(error)
 (work/'generation-receipt.json').write_text(json.dumps(receipt,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')
 print(json.dumps({'passed':receipt['passed'],'receipt':str(work/'generation-receipt.json')}));return 0 if receipt['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
