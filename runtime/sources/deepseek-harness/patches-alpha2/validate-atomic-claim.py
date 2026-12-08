#!/usr/bin/env python3
"""Validate standalone atomic claim candidate in a disposable package overlay."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / 'runtime/lib'))
import rtbuild
from engine_patch_decisions import tap_counts


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def link_directory(source, destination):
    if os.name == 'nt':
        subprocess.run(['cmd', '/d', '/c', 'mklink', '/J', str(destination), str(source)],
                       check=True, stdout=subprocess.DEVNULL)
    else:
        destination.symlink_to(source, target_is_directory=True)


def validate(prefix, node, report=None, lock_tree=False):
    prefix = prefix.resolve(strict=True)
    metadata = json.loads((HERE / 'atomic-claim-write-failure.json').read_text(encoding='utf-8'))
    patch = HERE / metadata['patch']
    target = metadata['target']
    package = Path('node_modules/@deepseek-ai/dsh-atomic-write')
    if target != (package / 'lib/index.js').as_posix() or patch.parent != HERE:
        raise ValueError('Unexpected candidate target')
    if sha(patch) != metadata['patchSha256'] or sha(prefix / target) != metadata['beforeSha256']:
        raise ValueError('Candidate patch or original package bytes differ')
    if lock_tree:
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        locked = ROOT / 'runtime/locks' / ('dsh-' + version)
        if version != '0.2.3-alpha.2' or any((prefix / name).read_bytes().replace(b'\r\n', b'\n') != (locked / name).read_bytes().replace(b'\r\n', b'\n')
                for name in ('package.json', 'package-lock.json')):
            raise ValueError('Candidate lock identity differs')
        alias = HERE / 'zzzzzzz-atomic-claim-write-failure-alpha2.diff'
        if alias.read_bytes() != patch.read_bytes():
            raise ValueError('Ordered series port differs from vetted atomic candidate')
        source = json.loads((ROOT / 'runtime/sources/deepseek-harness/source.json').read_text(encoding='utf-8'))
        if source['sha256'] != metadata['sourceSha256']:
            raise ValueError('Atomic candidate source identity differs')
    else:
        receipt = json.loads((prefix / 'source-build.json').read_text(encoding='utf-8'))
        if receipt['sourceSha256'] != metadata['sourceSha256']:
            raise ValueError('Candidate source archive differs')
    tests = metadata['tests']
    for test in tests:
        test_bytes = (ROOT / test['path']).read_bytes()
        test_digest = hashlib.sha256(test_bytes.replace(b'\r\n', b'\n') if lock_tree else test_bytes).hexdigest()
        if test_digest != test['sha256']:
            raise ValueError('Candidate regression test bytes differ')
    with tempfile.TemporaryDirectory(prefix='dsh-atomic-candidate-') as directory:
        overlay = Path(directory).resolve(strict=True)
        scoped = overlay / 'node_modules/@deepseek-ai'
        scoped.mkdir(parents=True)
        for entry in (prefix / 'node_modules').iterdir():
            if entry.name != '@deepseek-ai':
                if entry.is_dir():
                    link_directory(entry, overlay / 'node_modules' / entry.name)
                else:
                    shutil.copy2(entry, overlay / 'node_modules' / entry.name)
        for entry in (prefix / 'node_modules/@deepseek-ai').iterdir():
            destination = scoped / entry.name
            if entry.name == package.name:
                shutil.copytree(entry, destination)
            elif entry.is_dir():
                link_directory(entry, destination)
            else:
                shutil.copy2(entry, destination)
        files = rtbuild.parse_unified_diff(patch.read_text(encoding='utf-8'))
        if len(files) != 1 or files[0][0] != target:
            raise ValueError('Candidate must modify only its declared target')
        file = overlay / target
        file.write_bytes(rtbuild.apply_hunks(file.read_text(encoding='utf-8'), files[0][1], patch.name).encode('utf-8'))
        if sha(file) != metadata['afterSha256']:
            raise ValueError('Applied candidate bytes differ')
        environment = os.environ.copy()
        environment['DSH_PREFIX'] = str(overlay)
        checks = []
        for index, test in enumerate(tests):
            command = [node, '--test', '--test-reporter=tap', test['path']]
            run = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True, encoding='utf-8')
            counts = tap_counts(run.stdout)
            checks.append({'test': test['path'], 'returnCode': run.returncode, 'counts': counts,
                           'output': run.stdout, 'outputSha256': hashlib.sha256(run.stdout.encode()).hexdigest()})
            expected = metadata['expectedDeterministicTests'] if index == 0 else metadata['linuxOriginalTests']
            if index == 0 or sys.platform == 'linux':
                if run.returncode != 0 or counts != {'tests':expected,'pass':expected,'fail':0,'skipped':0,'cancelled':0,'todo':0}:
                    raise ValueError('Required atomic regression failed:\n' + run.stdout + run.stderr)
            elif sys.platform == 'win32':
                if (run.returncode != 1 or counts != {'tests':7,'pass':4,'fail':1,'skipped':2,'cancelled':0,'todo':0}
                        or '438 !== 384' not in run.stdout):
                    raise ValueError('Windows originals differ from documented mode/OS limitation:\n' + run.stdout + run.stderr)
        if sha(prefix / target) != metadata['beforeSha256']:
            raise ValueError('Original package bytes changed')
        evidence = {'schema':1, 'status':'candidate-validated' if sys.platform == 'linux' else 'linux-validation-pending',
                    'platform':sys.platform, 'prefixKind':'lock-tree' if lock_tree else 'source-build', 'sourceSha256':metadata['sourceSha256'],
                    'beforeSha256':metadata['beforeSha256'],'afterSha256':metadata['afterSha256'],
                    'checks':checks}
        if report is not None:
            report.write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+'\n',encoding='utf-8',newline='\n')
        print(json.dumps({**{k:v for k,v in evidence.items() if k!='checks'},'checks':[{k:v for k,v in c.items() if k not in ('output','outputSha256')} for c in checks]},indent=2))



if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', required=True, type=Path)
    parser.add_argument('--node', default='node')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--lock-tree', action='store_true', help='Validate exact repository lock identity instead of a source-build receipt')
    args = parser.parse_args()
    validate(args.prefix, args.node, args.report, lock_tree=args.lock_tree)
