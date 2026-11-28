#!/usr/bin/env python3
"""Validate standalone session id membership candidate in a disposable package overlay."""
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


def validate(prefix, node, report=None):
    prefix = prefix.resolve(strict=True)
    metadata = json.loads((HERE / 'session-id-membership.json').read_text(encoding='utf-8'))
    patch = HERE / metadata['patch']
    target = metadata['target']
    package = Path('node_modules/@deepseek-ai/dsh-session-query')
    if target != (package / 'lib/index.js').as_posix() or patch.parent != HERE:
        raise ValueError('Unexpected candidate target')
    if sha(patch) != metadata['patchSha256'] or sha(prefix / target) != metadata['beforeSha256']:
        raise ValueError('Candidate patch or original package bytes differ')
    receipt = json.loads((prefix / 'source-build.json').read_text(encoding='utf-8'))
    if receipt['sourceSha256'] != metadata['sourceSha256']:
        raise ValueError('Candidate source archive differs')
    tests = metadata['tests']
    for test in tests:
        if sha(ROOT / test['path']) != test['sha256']:
            raise ValueError('Candidate regression test bytes differ')
    with tempfile.TemporaryDirectory(prefix='dsh-header-candidate-') as directory:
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
        command = [node, '--test', '--test-reporter=tap', *[test['path'] for test in tests]]
        result = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True, encoding='utf-8')
        # Do not mistake skipped tests or successful process exit for behavior proof.
        counts = tap_counts(result.stdout)
        expected = {'tests': 4, 'pass': 4, 'fail': 0, 'skipped': 0, 'cancelled': 0, 'todo': 0}
        if result.returncode != 0 or counts != expected:
            raise ValueError('Candidate regressions did not pass completely:\n' + result.stdout + result.stderr)
        if sha(prefix / target) != metadata['beforeSha256']:
            raise ValueError('Original package target changed during validation')
        evidence = {'candidate':metadata['patch'],'status':'candidate-validated','counts':counts,'returnCode':result.returncode,'beforeSha256':metadata['beforeSha256'],'afterSha256':metadata['afterSha256'],'command':['node',*command[1:]],'output':result.stdout,'outputSha256':hashlib.sha256(result.stdout.encode()).hexdigest()}
        if report is not None:
            report.write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+'\n',encoding='utf-8',newline='\n')
        print(json.dumps({k:v for k,v in evidence.items() if k!='output'},indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', required=True, type=Path)
    parser.add_argument('--node', default='node')
    parser.add_argument('--report',type=Path)
    args = parser.parse_args()
    validate(args.prefix, args.node, args.report)
