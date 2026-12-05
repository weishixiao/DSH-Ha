#!/usr/bin/env python3
"""Validate deletion source seams; POSIX additionally exercises real lifecycle/leases."""
import argparse
import base64
import io
import platform
import tarfile
import urllib.request
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]


def run(command,env):
    try:
        p=subprocess.run(command,cwd=REPO,env=env,capture_output=True,text=True,timeout=120)
        return {'command':command,'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
    except subprocess.TimeoutExpired as exc:
        def text(value): return value.decode('utf-8',errors='replace') if isinstance(value,bytes) else value or ''
        return {'command':command,'exitCode':124,'stdout':text(exc.stdout),'stderr':text(exc.stderr),'timedOut':True}


def provision_native_lock(prefix, isolated):
    if platform.system() != 'Linux' or platform.machine() not in ('x86_64', 'aarch64'):
        raise ValueError('Native deletion lease test requires reviewed Linux architecture')
    cpu = 'x64' if platform.machine() == 'x86_64' else 'arm64'
    relative = 'node_modules/@deepseek-ai/node-addon-system-linux-' + cpu
    lock = json.loads((prefix / 'package-lock.json').read_text(encoding='utf-8'))
    entry = lock['packages'][relative]
    destination = isolated / relative
    if destination.exists():
        return {'package': relative, 'provisioned': False}
    with urllib.request.urlopen(entry['resolved'], timeout=30) as response:
        payload = response.read()
    algorithm, encoded = entry['integrity'].split('-', 1)
    if algorithm != 'sha512' or base64.b64encode(hashlib.sha512(payload).digest()).decode() != encoded:
        raise ValueError('Native optional dependency integrity differs from lock')
    destination.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(payload), mode='r:gz') as bundle:
        for member in bundle.getmembers():
            name = Path(member.name)
            if not name.parts or name.parts[0] != 'package' or member.issym() or member.islnk():
                raise ValueError('Unexpected native package tar member')
            target = destination.joinpath(*name.parts[1:])
            if not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError('Native package tar path escapes')
            if member.isdir(): target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.extractfile(member) as source: target.write_bytes(source.read())
                target.chmod(member.mode)
            else: raise ValueError('Unsupported native package member')
    return {'package': relative, 'provisioned': True, 'integrity': entry['integrity']}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--prefix',type=Path,required=True);p.add_argument('--node',required=True);p.add_argument('--report',type=Path,required=True)
    args=p.parse_args();prefix=args.prefix.resolve(strict=True)
    version=json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
    if version!='0.2.3-alpha.2':p.error('requires alpha.2 lock prefix')
    spec=importlib.util.spec_from_file_location('deletion_rtbuild',REPO/'runtime/lib/rtbuild.py')
    rt=importlib.util.module_from_spec(spec);spec.loader.exec_module(rt)
    patch=HERE/'zzzzzz-session-deletion-alpha2.diff'; originals={}; syntax=[]; tests=[];applied=[];native=None
    with tempfile.TemporaryDirectory(prefix='alpha2-deletion-') as temporary:
        root=Path(temporary);modules=root/'modules';modules.mkdir()
        for relative,hunks in rt.parse_unified_diff(patch.read_text(encoding='utf-8')):
            original=(prefix/relative).read_bytes();originals[relative]=original
            text=rt.apply_hunks(original.decode('utf-8'),hunks,patch.name)
            module=modules/(Path(relative).parts[2]+'.mjs');module.write_text(text,encoding='utf-8',newline='\n')
            syntax.append(run([args.node,'--check',str(module)],os.environ.copy()))
        env=dict(os.environ,DSH_PREFIX=str(prefix),DELETION_MODULES=str(modules))
        tests.append(run([args.node,'--test','--test-reporter=tap',str(HERE/'session-deletion-alpha2.test.mjs')],env))
        if os.name!='nt':
            isolated=root/'prefix'
            # Hardlinks save a complete dependency copy; every edit uses replace, never in-place write.
            shutil.copytree(prefix,isolated,copy_function=os.link,symlinks=True)
            pins=json.loads((REPO/'runtime/patches/pins.json').read_text(encoding='utf-8'))
            names,_=rt.select_dsh_patches(pins,str(REPO/'runtime/patches'),'ohos')
            for name in names:
                port=HERE/(name[:-5]+'-alpha2.diff');selected=port if port.exists() else REPO/'runtime/patches'/name
                for relative,hunks in rt.parse_unified_diff(selected.read_text(encoding='utf-8')):
                    source=isolated/relative
                    original=source.read_bytes();originals.setdefault(relative,(prefix/relative).read_bytes())
                    text=rt.apply_hunks(original.decode('utf-8'),hunks,name)
                    replacement=source.with_name(source.name+'.deletion-test')
                    replacement.write_text(text,encoding='utf-8',newline='\n');os.replace(replacement,source)
                applied.append(name)
                if name=='zzzzzz-session-deletion.diff':break
            companion=isolated/'node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/dsh-go-deletion.mjs'
            shutil.copyfile(REPO/'runtime/session-deletion/core.mjs',companion)
            native = provision_native_lock(prefix, isolated)
            env['DSH_PREFIX']=str(isolated)
            for name in ('session-deletion-core.test.mjs','session-deletion-inbox.test.mjs','session-deletion-inherited.test.mjs'):
                test_path = REPO/'runtime/tests'/name
                if name in ('session-deletion-inherited.test.mjs', 'session-deletion-inbox.test.mjs'):
                    text = test_path.read_text(encoding='utf-8')
                    if name == 'session-deletion-inherited.test.mjs':
                        old = "await load('dsh-experimental-agent-team', 'lib/types/projection.js')"
                        if text.count(old) != 1: raise ValueError('Inherited test fixture team import changed')
                        text = text.replace(old, "await load('dsh-agent-team', 'lib/types/projection.js')")
                        old = "establishCatalogChild(session, child.header, { mode: 'continuable', label: 'Synthetic child' })"
                        if text.count(old) != 1: raise ValueError('Inherited test catalog fixture changed')
                        text = text.replace(old, "establishCatalogChild(session, child.header, { mode: 'continuable', label: 'Synthetic child' }, 'synthetic-child')")
                    else:
                        old = '() => agent.inject(message()), () => agent.wakeDriver(), () => agent.runMaintenance(async () => {})'
                        if text.count(old) != 1: raise ValueError('Inbox retirement test fixture changed')
                        text = text.replace(old, '() => agent.inject(message()), () => agent.runMaintenance(async () => {})')
                        anchor = "    assert.equal(agent.phase.kind, 'idle');\n    assert.equal(f.modelCalls, 0);"
                        if text.count(anchor) != 1: raise ValueError('Inbox retirement assertion changed')
                        text = text.replace(anchor, "    assert.equal(agent.lifetimeSignal.aborted, true);\n    assert.equal(agent.wakeDriver(), undefined);\n" + anchor)
                    test_path = root / name
                    test_path.write_text(text, encoding='utf-8')
                tests.append(run([args.node,'--test','--test-reporter=tap',str(test_path)],env))
    unchanged=all((prefix/rel).read_bytes()==raw for rel,raw in originals.items())
    passed=unchanged and len(syntax)==9 and all(row['exitCode']==0 for row in syntax+tests)
    result={'schema':1,'dshVersion':version,'passed':passed,'prefixUnchanged':unchanged,
            'patchSha256':hashlib.sha256(patch.read_bytes()).hexdigest(),
            'companionSha256':hashlib.sha256((REPO/'runtime/session-deletion/core.mjs').read_bytes()).hexdigest(),
            'posixPersistenceTests':'executed' if os.name!='nt' else 'not-run: Windows directory fsync EPERM',
            'nativeTestDependency':native,'inheritedFixtureAdaptation':'team package renamed; catalog receives required child name',
            'inboxFixtureAdaptation':'retired lifetime wakeDriver is inert; other deleted input still throws',
            'appliedToIsolatedPrefix':applied,'syntax':syntax,'tests':tests}
    args.report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'passed':passed,'prefixUnchanged':unchanged,'tests':[r['exitCode'] for r in tests],'posixPersistenceTests':result['posixPersistenceTests']}))
    return 0 if passed else 1


if __name__=='__main__':raise SystemExit(main())
