#!/usr/bin/env python3
"""One-source patch retirement evidence, recorded from the original regression."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent
DECISIONS = RUNTIME / 'sources/deepseek-harness/mobile-patch-decisions.json'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tap_counts(output):
    counts = {}
    for name in ('tests', 'pass', 'fail', 'skipped', 'cancelled', 'todo'):
        matches = re.findall(r'^# ' + name + r' (\d+)\s*$', output, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError('Missing or ambiguous TAP count: ' + name)
        counts[name] = int(matches[0])
    return counts


def validate(document, source_sha, root=ROOT, prefix_digest=None):
    """Fail closed on changed inputs; only matching executed prefix evidence retires a patch."""
    if document.get('schema') != 1 or document.get('sourceSha256') != source_sha:
        raise ValueError('Patch decisions source identity differs')
    result = {}
    for row in document['decisions']:
        name = row['patch']
        if (name != 'zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-fs-parent-kind.diff'
                or name in result or row['status'] != 'upstream-satisfied'):
            raise ValueError('Invalid or duplicate patch decision')
        verification = row['verification']
        test = verification['test']
        if test != 'runtime/tests/fs-parent-kind.test.mjs' or verification['command'] != ['node', '--test', '--test-reporter=tap', test]:
            raise ValueError('Unexpected regression command')
        if row['patchSha256'] != sha(root / 'runtime/patches' / name):
            raise ValueError('Patch decision patch hash differs')
        if verification['testSha256'] != sha(root / test):
            raise ValueError('Patch decision test hash differs')
        verified = False
        evidence = row.get('evidence')
        if evidence is not None:
            counts = tap_counts(evidence['output'])
            expected = verification['expectedTests']
            if (expected != 12 or counts != {'tests': expected, 'pass': expected, 'fail': 0, 'skipped': 0, 'cancelled': 0, 'todo': 0}
                    or evidence['returnCode'] != 0
                    or evidence['sourceSha256'] != source_sha
                    or evidence['patchSha256'] != row['patchSha256']
                    or evidence['testSha256'] != verification['testSha256']
                    or evidence['command'] != verification['command']
                    or evidence['outputSha256'] != hashlib.sha256(evidence['output'].encode()).hexdigest()):
                raise ValueError('Patch decision regression evidence differs or did not pass')
            verified = prefix_digest is not None and evidence['prefixTreeSha256'] == prefix_digest
        result[name] = {'verified': verified, 'reason': row['reason']}
    return result


def record(prefix, node='node', evidence_out=None):
    """Run pinned regressions; default updates repository evidence, explicit output leaves it untouched."""
    # Isolated Python (-I) excludes this script's directory from sys.path.
    # Resolve the sibling explicitly, including when called by engine_source's CLI.
    import sys
    engine_source = sys.modules.get('engine_source')
    if engine_source is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location('engine_source', RUNTIME / 'lib/engine_source.py')
        engine_source = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(engine_source)
    destination = DECISIONS if evidence_out is None else Path(evidence_out)
    if destination.resolve().is_relative_to(prefix.resolve()):
        raise ValueError('Evidence output must be outside the immutable prefix')
    document = json.loads(DECISIONS.read_text(encoding='utf-8'))
    manifest = json.loads((engine_source.SOURCE / 'source.json').read_text(encoding='utf-8'))
    receipt = json.loads((prefix / 'source-build.json').read_text(encoding='utf-8'))
    validate(document, manifest['sha256'])
    digest = engine_source.tree_digest(prefix)
    if receipt['sourceSha256'] != manifest['sha256'] or receipt['treeSha256'] != digest:
        raise ValueError('Regression prefix differs from pinned source or original built bytes')
    environment = os.environ.copy()
    environment['DSH_TEST_PREFIX'] = str(prefix.resolve())
    for row in document['decisions']:
        command = row['verification']['command']
        run = subprocess.run([node, *command[1:]], cwd=ROOT, env=environment, capture_output=True, text=True, encoding='utf-8')
        if run.returncode != 0:
            raise ValueError('Regression failed: ' + run.stdout + run.stderr)
        row['evidence'] = {
            'sourceSha256': manifest['sha256'], 'patchSha256': row['patchSha256'],
            'testSha256': row['verification']['testSha256'], 'prefixTreeSha256': digest,
            'nodeVersion': subprocess.check_output([node, '--version'], text=True).strip(),
            'command': command, 'environment': {'DSH_TEST_PREFIX': '<verified-prefix>'},
            'returnCode': run.returncode, 'output': run.stdout,
            'outputSha256': hashlib.sha256(run.stdout.encode()).hexdigest(),
        }
    if engine_source.tree_digest(prefix) != digest:
        raise ValueError('Regression changed the prefix bytes')
    validate(document, manifest['sha256'], prefix_digest=digest)
    # TAP stdout contains only test names/counts/timings, never the local prefix path.
    destination.write_text(json.dumps(document, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
    print('Recorded upstream-satisfied regression: 12 pass, 0 skipped; prefix tree ' + digest)
    return document


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--record', action='store_true', required=True)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--node', default='node')
    parser.add_argument('--evidence-out', type=Path, help='Write executed evidence here instead of updating repository decisions')
    args = parser.parse_args()
    record(args.prefix, args.node, args.evidence_out)
