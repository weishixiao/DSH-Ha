#!/usr/bin/env python3
"""Validate alpha.2 workspace logical paths using temporary actual modules."""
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
    spec=importlib.util.spec_from_file_location('grant_rt',REPO/'runtime/lib/rtbuild.py');rt=importlib.util.module_from_spec(spec);spec.loader.exec_module(rt)
    patch=HERE/'ohos-workspace-grant-paths-alpha2.diff';originals={};checks=[]
    with tempfile.TemporaryDirectory(prefix='alpha2-grant-') as temporary:
        modules=Path(temporary)
        for relative,hunks in rt.parse_unified_diff(patch.read_text(encoding='utf-8')):
            original=(prefix/relative).read_bytes();originals[relative]=original
            text=rt.apply_hunks(original.decode('utf-8'),hunks,patch.name)
            module=modules/(Path(relative).parts[2]+'.mjs');module.write_text(text,encoding='utf-8',newline='\n')
            syntax=subprocess.run([a.node,'--check',str(module)],capture_output=True,text=True)
            checks.append({'module':relative,'exitCode':syntax.returncode,'stderr':syntax.stderr,
                           'beforeSha256':hashlib.sha256(original).hexdigest(),'afterSha256':hashlib.sha256(text.encode()).hexdigest()})
        env=dict(os.environ,DSH_PREFIX=str(prefix),OHOS_GRANT_MODULES=str(modules))
        tests=subprocess.run([a.node,'--test','--test-reporter=tap',str(HERE/'ohos-workspace-grant-paths-alpha2.test.mjs')],env=env,capture_output=True,text=True)
    unchanged=all((prefix/name).read_bytes()==raw for name,raw in originals.items())
    passed=unchanged and len(checks)==3 and all(c['exitCode']==0 for c in checks) and tests.returncode==0
    a.report.write_text(json.dumps({'schema':1,'passed':passed,'prefixUnchanged':unchanged,'modules':checks,
        'patchSha256':hashlib.sha256(patch.read_bytes()).hexdigest(),'tests':{'exitCode':tests.returncode,'stdout':tests.stdout,'stderr':tests.stderr}},indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'passed':passed,'prefixUnchanged':unchanged,'tests':tests.returncode}));return 0 if passed else 1
if __name__=='__main__':raise SystemExit(main())
