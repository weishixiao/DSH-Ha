#!/usr/bin/env python3
"""Validate the fixed seven alpha2 candidates together; never selects runtime defaults."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('header',HERE/'validate-jsonl-header.py')
header=importlib.util.module_from_spec(spec);spec.loader.exec_module(header)
ROOT=header.ROOT
from engine_source import tree_digest
ALLOWED=['jsonl-header-first-read.diff','jsonl-root-check-retry.diff','jsonl-decoder-stream-buffer.diff','jsonl-frozen-live-event.diff','atomic-claim-write-failure.diff','session-id-membership.diff','phone-caller.diff']

def validate(prefix,node,report=None):
 prefix=prefix.resolve(strict=True);manifest=json.loads((HERE/'candidate-set.json').read_text(encoding='utf-8'))
 if manifest['schema']!=1 or [x['patch'] for x in manifest['patches']]!=ALLOWED:raise ValueError('Unexpected candidate set/order')
 receipt=json.loads((prefix/'source-build.json').read_text(encoding='utf-8'));original_tree=tree_digest(prefix)
 if receipt['sourceSha256']!=manifest['sourceSha256'] or receipt['treeSha256']!=original_tree:raise ValueError('Source prefix identity changed')
 for item in manifest['metadata']:
  if Path(item['path']).name!=item['path'] or header.sha(HERE/item['path'])!=item['sha256']:raise ValueError('Candidate metadata changed')
 for item in manifest['tests']:
  if header.sha(ROOT/item['path'])!=item['sha256']:raise ValueError('Test identity changed')
 before={};state={};packages=set(manifest['extraCopiedConsumers'])
 for patch in manifest['patches']:
  if header.sha(HERE/patch['patch'])!=patch['patchSha256']:raise ValueError('Patch changed')
  for row in patch['files']:
   rel=row['target'];parts=Path(rel).parts
   if len(parts)<4 or parts[:2]!=('node_modules','@deepseek-ai') or '..' in parts:raise ValueError('Unexpected patch target')
   packages.add(parts[2])
   if rel in state and state[rel]!=row['beforeSha256']:raise ValueError('Repeated target does not form a hash chain')
   if rel not in before:
    before[rel]=header.sha(prefix/rel)
    if before[rel]!=row['beforeSha256']:raise ValueError('Original target bytes changed')
   state[rel]=row['afterSha256']
 with tempfile.TemporaryDirectory(prefix='dsh-candidate-set-') as directory:
  overlay=Path(directory).resolve();scoped=overlay/'node_modules/@deepseek-ai';scoped.mkdir(parents=True)
  for entry in (prefix/'node_modules').iterdir():
   if entry.name!='@deepseek-ai':
    dest=overlay/'node_modules'/entry.name
    if entry.is_dir():header.link_directory(entry,dest)
    else:shutil.copy2(entry,dest)
  for entry in (prefix/'node_modules/@deepseek-ai').iterdir():
   dest=scoped/entry.name
   if entry.name in packages:shutil.copytree(entry,dest)
   elif entry.is_dir():header.link_directory(entry,dest)
   else:shutil.copy2(entry,dest)
  for patch in manifest['patches']:
   files=header.rtbuild.parse_unified_diff((HERE/patch['patch']).read_text(encoding='utf-8'));expected={r['target']:r for r in patch['files']}
   if len(files)!=len(expected) or {rel for rel,_ in files}!=set(expected):raise ValueError('Patch target list differs')
   for rel,hunks in files:
    file=overlay/rel
    if header.sha(file)!=expected[rel]['beforeSha256']:raise ValueError('Apply chain before differs')
    file.write_bytes(header.rtbuild.apply_hunks(file.read_text(encoding='utf-8'),hunks,patch['patch']).encode())
    if header.sha(file)!=expected[rel]['afterSha256']:raise ValueError('Apply chain after differs')
  environment=os.environ.copy();environment['DSH_PREFIX']=str(overlay);checks=[]
  for group in manifest['groups']:
   command=[node,'--test','--test-reporter=tap',*group['tests']]
   run=subprocess.run(command,cwd=ROOT,env=environment,capture_output=True,text=True,encoding='utf-8');counts=header.tap_counts(run.stdout)
   expected={'tests':group['expected'],'pass':group['expected'],'fail':0,'skipped':0,'cancelled':0,'todo':0}
   if group.get('linuxRequired') and sys.platform!='linux':
    # Preserve the original POSIX permissions assertion and expose the exact Windows limitation.
    if sys.platform!='win32' or run.returncode!=1 or counts!={'tests':7,'pass':4,'fail':1,'skipped':2,'cancelled':0,'todo':0} or '438 !== 384' not in run.stdout:raise ValueError('Unexpected non-Linux original result:\n'+run.stdout+run.stderr)
    status='linux-validation-pending'
   else:
    if run.returncode!=0 or counts!=expected:raise ValueError(group['name']+' failed:\n'+run.stdout+run.stderr)
    status='passed'
   checks.append({'name':group['name'],'status':status,'command':['node',*command[1:]],'returnCode':run.returncode,'counts':counts,'output':run.stdout,'outputSha256':hashlib.sha256(run.stdout.encode()).hexdigest()})
  if tree_digest(prefix)!=original_tree:raise ValueError('Original full prefix changed during validation')
  evidence={'schema':1,'status':'candidate-set-validated' if sys.platform=='linux' else 'linux-validation-pending','platform':sys.platform,'node':subprocess.check_output([node,'--version'],text=True).strip(),'sourceSha256':manifest['sourceSha256'],'manifestSha256':header.sha(HERE/'candidate-set.json'),'originalPrefixTreeSha256':original_tree,'finalTargets':state,'checks':checks}
  if report:report.write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+'\n',encoding='utf-8',newline='\n')
  print(json.dumps({'status':evidence['status'],'platform':sys.platform,'checks':[{k:v for k,v in c.items() if k not in ('output','outputSha256','command')} for c in checks]},indent=2))
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--prefix',type=Path,required=True);parser.add_argument('--node',default='node');parser.add_argument('--report',type=Path);args=parser.parse_args();validate(args.prefix,args.node,args.report)
