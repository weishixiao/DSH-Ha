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


LOCK_VERSION = '0.2.3-alpha.2'
LOCK_TESTS = {
    'zzzzzzzzzzzzzzzz-read-line-cr-truncation.diff': ('runtime/sources/deepseek-harness/patches-alpha2/read-line-cr-upstream.test.mjs', 18),
    'zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-fs-parent-kind.diff': ('runtime/tests/fs-parent-kind.test.mjs', 12),
}
LOCK_DECISIONS = RUNTIME / 'sources/deepseek-harness/patches-alpha2/lock-upstream-decisions.json'


def lock_identity(prefix, root=ROOT):
    """Identity of the unpatched npm tree, never a source-build receipt substitute."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('lock_engine_source', root / 'runtime/lib/engine_source.py')
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    source = json.loads((root / 'runtime/sources/deepseek-harness/source.json').read_text(encoding='utf-8'))
    if source['version'] != LOCK_VERSION:
        raise ValueError('Lock decision source version differs')
    version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
    if version != LOCK_VERSION:
        raise ValueError('Lock decision prefix version differs')
    locks = root / 'runtime/locks' / ('dsh-' + version)
    identity = {'version': version, 'sourceSha256': source['sha256'], 'sourceManifestSha256': sha(root / 'runtime/sources/deepseek-harness/source.json')}
    for name in ('package.json', 'package-lock.json'):
        # Git's Windows checkout converts repository text to CRLF; bind the exact
        # LF npm input, without weakening package/module/tree byte hashes.
        canonical = lambda path: hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
        digest = canonical(locks / name)
        if canonical(prefix / name) != digest:
            raise ValueError('Lock decision npm input differs: ' + name)
        identity[name + 'Sha256'] = digest
    identity['prefixTreeSha256'] = engine.tree_digest(prefix)
    return identity


def validate_lock(document, prefix, root=ROOT):
    """Validate once against the pristine lock prefix before applying any overlay."""
    identity = lock_identity(prefix, root)
    if document.get('schema') != 2 or document.get('identity') != identity:
        raise ValueError('Lock decision identity differs')
    result = {}
    for row in document['decisions']:
        name = row['patch']
        if name not in LOCK_TESTS or name in result or row['status'] != 'upstream-satisfied':
            raise ValueError('Invalid or duplicate lock decision')
        test, expected = LOCK_TESTS[name]
        command = ['node', '--test', '--test-isolation=none', '--test-reporter=tap', test]
        evidence = row['evidence']
        if (row['patchSha256'] != sha(root / 'runtime/patches' / name)
                or row['testSha256'] != sha(root / test)
                or evidence['identity'] != identity
                or evidence['patchSha256'] != row['patchSha256']
                or evidence['testSha256'] != row['testSha256']
                or evidence['command'] != command
                or evidence['returnCode'] != 0
                or evidence['outputSha256'] != hashlib.sha256(evidence['output'].encode()).hexdigest()
                or evidence['stderrSha256'] != hashlib.sha256(evidence['stderr'].encode()).hexdigest()
                or not re.fullmatch(r'v\d+\.\d+\.\d+', evidence['nodeVersion'])
                or tap_counts(evidence['output']) != {'tests': expected, 'pass': expected, 'fail': 0, 'skipped': 0, 'cancelled': 0, 'todo': 0}):
            raise ValueError('Lock decision regression evidence differs or did not pass')
        result[name] = {'verified': True, 'reason': row['reason']}
    if set(result) != set(LOCK_TESTS):
        raise ValueError('Lock decisions incomplete')
    return result


def record_lock(prefix, node='node', evidence_out=LOCK_DECISIONS, root=ROOT):
    """Execute the reviewed lock regressions and write evidence only after validation."""
    prefix = Path(prefix).resolve(strict=True)
    destination = Path(evidence_out)
    if destination.resolve().is_relative_to(prefix):
        raise ValueError('Evidence output must be outside the immutable prefix')
    identity = lock_identity(prefix, root)
    document = {'schema': 2, 'identity': identity, 'decisions': []}
    env = dict(os.environ, DSH_PREFIX=str(prefix), DSH_TEST_PREFIX=str(prefix))
    node_version = subprocess.check_output([node, '--version'], text=True).strip()
    for name, (test, _) in LOCK_TESTS.items():
        command = ['node', '--test', '--test-isolation=none', '--test-reporter=tap', test]
        run = subprocess.run([node, *command[1:]], cwd=root, env=env, capture_output=True, text=True, encoding='utf-8', timeout=120)
        row = {'patch': name, 'status': 'upstream-satisfied', 'reason': 'Unpatched alpha.2 npm lock tree passes the reviewed filesystem regression',
               'patchSha256': sha(root / 'runtime/patches' / name), 'testSha256': sha(root / test)}
        row['evidence'] = {'identity': identity, 'patchSha256': row['patchSha256'], 'testSha256': row['testSha256'],
            'nodeVersion': node_version, 'command': command, 'returnCode': run.returncode,
            'output': run.stdout, 'outputSha256': hashlib.sha256(run.stdout.encode()).hexdigest(),
            'stderr': run.stderr, 'stderrSha256': hashlib.sha256(run.stderr.encode()).hexdigest()}
        document['decisions'].append(row)
    validate_lock(document, prefix, root)
    destination.write_text(json.dumps(document, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
    return document


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--record', action='store_true', required=True)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--node', default='node')
    parser.add_argument('--evidence-out', type=Path, help='Write executed evidence here instead of updating repository decisions')
    args = parser.parse_args()
    record(args.prefix, args.node, args.evidence_out)
