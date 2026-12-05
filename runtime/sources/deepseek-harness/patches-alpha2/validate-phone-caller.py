#!/usr/bin/env python3
"""Explicit Android stdio caller candidate; iOS direct bridge already owns execution identity."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import hashlib
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('header',HERE/'validate-jsonl-header.py')
header=importlib.util.module_from_spec(spec);spec.loader.exec_module(header)
ROOT=header.ROOT

def validate(prefix,node,report=None):
 prefix=prefix.resolve(strict=True);meta=json.loads((HERE/'phone-caller.json').read_text(encoding='utf-8'));patch=HERE/meta['patch']
 if header.sha(patch)!=meta['patchSha256']:raise ValueError('Patch changed')
 if json.loads((prefix/'source-build.json').read_text())['sourceSha256']!=meta['sourceSha256']:raise ValueError('Source changed')
 for row in meta['files']:
  if header.sha(prefix/row['target'])!=row['beforeSha256']:raise ValueError('Original bytes changed: '+row['target'])
 for test in meta['tests']:
  if header.sha(ROOT/test['path'])!=test['sha256']:raise ValueError('Test bytes changed')
 packages={row['target'].split('/')[2] for row in meta['files']} | {'dsh-tool-executor-native'}
 with tempfile.TemporaryDirectory(prefix='phone-caller-') as directory:
  overlay=Path(directory).resolve();scoped=overlay/'node_modules/@deepseek-ai';scoped.mkdir(parents=True)
  for entry in (prefix/'node_modules').iterdir():
   if entry.name!='@deepseek-ai':
    destination=overlay/'node_modules'/entry.name
    if entry.is_dir():header.link_directory(entry,destination)
    else:shutil.copy2(entry,destination)
  for entry in (prefix/'node_modules/@deepseek-ai').iterdir():
   destination=scoped/entry.name
   if entry.name in packages:shutil.copytree(entry,destination)
   elif entry.is_dir():header.link_directory(entry,destination)
   else:shutil.copy2(entry,destination)
  files=header.rtbuild.parse_unified_diff(patch.read_text(encoding='utf-8'))
  expected={row['target']:row for row in meta['files']}
  if {rel for rel,_ in files}!=set(expected):raise ValueError('Unexpected patch targets')
  for rel,hunks in files:
   path=overlay/rel;path.write_bytes(header.rtbuild.apply_hunks(path.read_text(encoding='utf-8'),hunks,patch.name).encode())
   if header.sha(path)!=expected[rel]['afterSha256']:raise ValueError('Applied bytes changed')
  env=os.environ.copy();env['DSH_PREFIX']=str(overlay)
  cmd=[node,'--test','--test-reporter=tap','runtime/sources/deepseek-harness/patches-alpha2/phone-caller.test.mjs']
  run=subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8');counts=header.tap_counts(run.stdout)
  if run.returncode!=0 or counts!={'tests':4,'pass':4,'fail':0,'skipped':0,'cancelled':0,'todo':0}:raise ValueError(run.stdout+run.stderr)
  for row in meta['files']:
   if header.sha(prefix/row['target'])!=row['beforeSha256']:raise ValueError('Original prefix changed')
  evidence={'status':'candidate-validated','targetPlatforms':['android-managed-stdio'],'iosLocalRequired':False,'counts':counts,'files':meta['files'],'command':['node',*cmd[1:]],'output':run.stdout,'outputSha256':hashlib.sha256(run.stdout.encode()).hexdigest()}
  if report:report.write_text(json.dumps(evidence,indent=2)+'\n',encoding='utf-8',newline='\n')
  print(json.dumps({'status':evidence['status'],'counts':counts},indent=2))
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--prefix',type=Path,required=True);parser.add_argument('--node',default='node');parser.add_argument('--report',type=Path);a=parser.parse_args();validate(a.prefix,a.node,a.report)
