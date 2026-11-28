#!/usr/bin/env python3
"""Validate explicit header + root-retry + decoder-buffer candidates without modifying the source prefix."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('header_validator', HERE / 'validate-jsonl-header.py')
header = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(header)
ROOT = header.ROOT


def validate(prefix, node, report=None):
    prefix = prefix.resolve(strict=True)
    metadata = json.loads((HERE / 'jsonl-decoder-stream-buffer.json').read_text(encoding='utf-8'))
    target = metadata['target']
    package = Path('node_modules/@deepseek-ai/dsh-session-persistence-jsonl')
    if target != (package / 'lib/index.js').as_posix() or len(metadata['patches']) != 3:
        raise ValueError('Unexpected candidate chain target')
    receipt = json.loads((prefix / 'source-build.json').read_text(encoding='utf-8'))
    if receipt['sourceSha256'] != metadata['sourceSha256']:
        raise ValueError('Candidate source identity differs')
    before = header.sha(prefix / target)
    if before != metadata['patches'][0]['beforeSha256']:
        raise ValueError('Original package bytes differ')
    if header.sha(ROOT / metadata['originalPatch']) != metadata['originalPatchSha256']:
        raise ValueError('Original patch bytes differ')
    for item in metadata['patches']:
        if Path(item['patch']).name != item['patch'] or header.sha(HERE / item['patch']) != item['patchSha256']:
            raise ValueError('Candidate patch bytes differ')
    for item in metadata['tests']:
        if header.sha(ROOT / item['path']) != item['sha256']:
            raise ValueError('Candidate regression bytes differ')
    with tempfile.TemporaryDirectory(prefix='dsh-decoder-buffer-') as directory:
        overlay = Path(directory).resolve(strict=True)
        scoped = overlay / 'node_modules/@deepseek-ai'
        scoped.mkdir(parents=True)
        for entry in (prefix / 'node_modules').iterdir():
            if entry.name != '@deepseek-ai':
                destination = overlay / 'node_modules' / entry.name
                if entry.is_dir():
                    header.link_directory(entry, destination)
                else:
                    shutil.copy2(entry, destination)
        for entry in (prefix / 'node_modules/@deepseek-ai').iterdir():
            destination = scoped / entry.name
            if entry.name == package.name:
                shutil.copytree(entry, destination)
            elif entry.is_dir():
                header.link_directory(entry, destination)
            else:
                shutil.copy2(entry, destination)
        file = overlay / target
        for item in metadata['patches']:
            if header.sha(file) != item['beforeSha256']:
                raise ValueError('Candidate chain before hash differs')
            files = header.rtbuild.parse_unified_diff((HERE / item['patch']).read_text(encoding='utf-8'))
            if len(files) != 1 or files[0][0] != target:
                raise ValueError('Candidate touches undeclared target')
            file.write_bytes(header.rtbuild.apply_hunks(file.read_text(encoding='utf-8'), files[0][1], item['patch']).encode('utf-8'))
            if header.sha(file) != item['afterSha256']:
                raise ValueError('Candidate chain after hash differs')
        command = [node, '--test', '--test-reporter=tap', *[item['path'] for item in metadata['tests']]]
        environment = os.environ.copy()
        environment['DSH_PREFIX'] = str(overlay)
        run = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True, encoding='utf-8')
        counts = header.tap_counts(run.stdout)
        expected = {'tests': metadata['expectedTests'], 'pass': metadata['expectedTests'], 'fail': 0, 'skipped': 0, 'cancelled': 0, 'todo': 0}
        if run.returncode != 0 or counts != expected:
            raise ValueError('Candidate chain regression failed:\n' + run.stdout + run.stderr)
        if header.sha(prefix / target) != before:
            raise ValueError('Original prefix target changed')
        evidence = {'schema': 1, 'status': 'candidate-validated', 'sourceSha256': metadata['sourceSha256'],
                    'patches': metadata['patches'], 'tests': metadata['tests'], 'command': ['node', *command[1:]],
                    'environment': {'DSH_PREFIX': '<isolated-overlay>'}, 'returnCode': run.returncode,
                    'counts': counts, 'output': run.stdout,
                    'outputSha256': hashlib.sha256(run.stdout.encode()).hexdigest()}
        if report is not None:
            report.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
        print(json.dumps({'status': evidence['status'], 'counts': counts, 'afterSha256': metadata['patches'][-1]['afterSha256']}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', required=True, type=Path)
    parser.add_argument('--node', default='node')
    parser.add_argument('--report', type=Path, help='Optional machine-generated execution evidence')
    args = parser.parse_args()
    validate(args.prefix, args.node, args.report)
