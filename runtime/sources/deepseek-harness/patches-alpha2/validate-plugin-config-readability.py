#!/usr/bin/env python3
"""Validate alpha.2 read-only ownership and JSON503 on actual staged modules."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix',type=Path,required=True)
    parser.add_argument('--node',required=True)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    prefix=args.prefix.resolve(strict=True)
    version=json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
    if version!='0.2.3-alpha.2': parser.error('requires alpha.2 lock prefix')
    spec=importlib.util.spec_from_file_location('readability_rtbuild',REPO/'runtime/lib/rtbuild.py')
    rt=importlib.util.module_from_spec(spec);spec.loader.exec_module(rt)
    originals={};overlay={};patches=[];syntax=[];results=[]
    for name in ('route-guard-alpha2.diff','zzz-config-editor-path-alpha2.diff','zzzz-plugin-config-readability-alpha2.diff'):
        patch=HERE/name
        patches.append({'name':name,'sha256':hashlib.sha256(patch.read_bytes()).hexdigest()})
        for relative,hunks in rt.parse_unified_diff(patch.read_text(encoding='utf-8')):
            path=Path(relative)
            if path.parts[:2]!=('node_modules','@deepseek-ai') or path.parts[-2:]!=('lib','index.js'):
                raise ValueError('unexpected target: '+relative)
            if relative not in originals: originals[relative]=(prefix/relative).read_bytes()
            overlay[relative]=rt.apply_hunks(overlay.get(relative,originals[relative].decode('utf-8')),hunks,name)
    with tempfile.TemporaryDirectory(prefix='alpha2-readability-') as directory:
        modules=Path(directory)
        for relative,text in overlay.items():
            module=modules/(Path(relative).parts[2]+'.mjs')
            module.write_text(text,encoding='utf-8',newline='\n')
            check=subprocess.run([args.node,'--check',str(module)],capture_output=True,text=True)
            syntax.append({'path':relative,'exitCode':check.returncode,'stderr':check.stderr,
                           'afterSha256':hashlib.sha256(text.encode()).hexdigest()})
        env=dict(os.environ,DSH_PREFIX=str(prefix),READABILITY_MODULES=str(modules),WEBSERVER_MODULE=str(modules/'dsh-host-webserver.mjs'))
        for name in ('readability-alpha2-writable.test.mjs','readability-alpha2-http.test.mjs'):
            run=subprocess.run([args.node,'--test','--test-reporter=tap',str(HERE/name)],env=env,capture_output=True,text=True)
            results.append({'test':name,'testSha256':hashlib.sha256((HERE/name).read_bytes()).hexdigest(),
                            'exitCode':run.returncode,'output':run.stdout,'stderr':run.stderr})
    unchanged=all((prefix/name).read_bytes()==raw for name,raw in originals.items())
    passed=unchanged and len(overlay)==3 and all(r['exitCode']==0 for r in syntax+results)
    args.report.write_text(json.dumps({'schema':1,'dshVersion':version,'passed':passed,'prefixUnchanged':unchanged,
        'patches':patches,'syntax':syntax,'tests':results},indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'modules':len(overlay),'testExitCodes':[r['exitCode'] for r in results],'prefixUnchanged':unchanged,'passed':passed}))
    return 0 if passed else 1


if __name__=='__main__': raise SystemExit(main())
