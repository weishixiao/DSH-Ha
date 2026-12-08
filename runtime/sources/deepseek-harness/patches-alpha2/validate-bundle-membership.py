#!/usr/bin/env python3
"""Verify actual public listBundles membership on an immutable alpha.2 prefix."""
import argparse, hashlib, importlib.util, json, os
from pathlib import Path
import subprocess, tempfile
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prefix',type=Path,required=True);p.add_argument('--node',required=True);p.add_argument('--report',type=Path,required=True)
    a=p.parse_args();prefix=a.prefix.resolve(strict=True)
    version=json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
    if version!='0.2.3-alpha.2':p.error('requires alpha.2 prefix')
    spec=importlib.util.spec_from_file_location('member_rt',REPO/'runtime/lib/rtbuild.py');rt=importlib.util.module_from_spec(spec);spec.loader.exec_module(rt)
    patch=HERE/'zzzzzzz-bundle-membership-alpha2.diff'
    parsed=rt.parse_unified_diff(patch.read_text(encoding='utf-8'))
    expected='node_modules/@deepseek-ai/dsh-plugin-manager/lib/index.js'
    if len(parsed)!=1 or parsed[0][0]!=expected:raise ValueError('Unexpected membership target')
    original=(prefix/expected).read_bytes();candidate=rt.apply_hunks(original.decode(),parsed[0][1],patch.name)
    with tempfile.TemporaryDirectory(prefix='alpha2-membership-') as directory:
        module=Path(directory)/'manager.mjs';module.write_text(candidate,encoding='utf-8',newline='\n')
        syntax=subprocess.run([a.node,'--check',str(module)],capture_output=True,text=True)
        env=dict(os.environ,DSH_PREFIX=str(prefix),MEMBERSHIP_MODULE=str(module))
        tests=subprocess.run([a.node,'--test','--test-reporter=tap',str(HERE/'bundle-membership-alpha2.test.mjs')],env=env,capture_output=True,text=True,timeout=120)
    unchanged=(prefix/expected).read_bytes()==original
    passed=unchanged and syntax.returncode==tests.returncode==0
    doc={'schema':1,'dshVersion':version,'passed':passed,'prefixUnchanged':unchanged,
         'patchSha256':hashlib.sha256(patch.read_bytes()).hexdigest(),'beforeSha256':hashlib.sha256(original).hexdigest(),
         'afterSha256':hashlib.sha256(candidate.encode()).hexdigest(),'syntaxExitCode':syntax.returncode,
         'test':{'exitCode':tests.returncode,'output':tests.stdout,'stderr':tests.stderr}}
    a.report.write_text(json.dumps(doc,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'passed':passed,'prefixUnchanged':unchanged,'syntax':syntax.returncode,'tests':tests.returncode}))
    return 0 if passed else 1
if __name__=='__main__':raise SystemExit(main())
