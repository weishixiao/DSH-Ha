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
    identity = {'version': version, 'sourceSha256': source['sha256'],
                # Repository text input: bind the LF-canonical manifest hash, the
                # same policy as the lock files below, so a registry recorded on
                # a Windows CRLF checkout verifies on a Linux LF checkout.
                'sourceManifestSha256': canonical_sha(root / 'runtime/sources/deepseek-harness/source.json')}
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


# ---------------------------------------------------------------------------
# Versioned retirement registry (schema 3): upstream-satisfied patches whose
# regressions pass on the UNPATCHED alpha.2 lock tree. Old patch files stay in
# runtime/patches/ untouched; the ordered scan still reports them honestly as
# blocked. The registry is NOT yet consumed by the composition gate: nothing
# here skips a patch to fake green, and no registry row claims formal retirement
# until the composition gate consumes it (future work).
# ---------------------------------------------------------------------------
RETIREMENT_TESTS = {
    'zzzzzzzzzzzzzzzz-read-line-cr-truncation.diff': ('runtime/sources/deepseek-harness/patches-alpha2/read-line-cr-upstream.test.mjs', 18),
    'zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-fs-parent-kind.diff': ('runtime/tests/fs-parent-kind.test.mjs', 12),
}
# The agent-team investigation proves only that the old target disappeared; it
# does NOT prove the original inherited-prefix/claimed/settlement/cold-resume
# invariants still hold. It stays pending manual review: verified=false, never
# consumable, never a skip.
RETIREMENT_PENDING = {
    'zzzzzzzzzz-agent-team-input-recovery.diff': 'pending-manual-review',
}
RETIREMENT_ORDER = list(RETIREMENT_TESTS) + list(RETIREMENT_PENDING)
RETIREMENT = RUNTIME / 'sources/deepseek-harness/patches-alpha2/retirement-decisions.json'


def supported_node(version):
    """The engine-supported Node majors/minors; reuse engine_source's rule so the
    registry evidence cannot be recorded on a Node the composition would reject."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('retire_engine_source', ROOT / 'runtime/lib/engine_source.py')
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    return engine.supported_node(version)


def canonical_sha(path):
    """LF-canonical sha256 for repository text files.

    Git's Windows checkout converts repository text to CRLF; binding the raw
    bytes would make a registry recorded on Windows unverifiable on Linux. The
    prefix modules themselves keep their original npm-produced bytes (already
    LF) - only the repository-input hashes are canonicalized.
    """
    return hashlib.sha256(Path(path).read_bytes().replace(b'\r\n', b'\n')).hexdigest()


# Private opt-in Office replacement extension for schema 3.
# This fragment is inserted into engine_patch_decisions.py; no missing-target inference.
OFFICE_PATCH = 'office-converter-lazy.diff'
OFFICE_FIXTURE = 'runtime/sources/deepseek-harness/patches-alpha2/reviewed-office-lazy.test.mjs'
OFFICE_TARGET = 'node_modules/@deepseek-ai/dsh-office-kit/lib/index.js'
OFFICE_MODES = {'precancel': 4, 'memo': 1, 'retry': 1}
OFFICE_CONTRACT = 'office-lazy-constructor-public-preabort-zero-kit-v1'
OFFICE_FIXTURE_SHA = 'f1e94c6ef6b3de6e22b74a313d30d1b4a9e160865d40445eae9b48f6a9f3cfeb'
OFFICE_MODULE_SHA = '8748544d90606c1bb32db6941f612069885f0bc11650a39ec2336d338fe01d93'


def office_replacement_identity(prefix, root=ROOT):
    prefix, root = Path(prefix), Path(root)
    old = 'node_modules/@deepseek-ai/dsh-office-to-pdf'
    new = 'node_modules/@deepseek-ai/dsh-office-kit'
    lock_path = root / 'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json'
    lock = json.loads(lock_path.read_text(encoding='utf-8'))['packages']
    actual = json.loads((prefix / 'package-lock.json').read_text(encoding='utf-8'))['packages']
    if old in lock or old in actual or (prefix / old).exists():
        raise ValueError('Office old package must be absent')
    source, installed = lock[new], json.loads((prefix / new / 'package.json').read_text(encoding='utf-8'))
    if (source['version'] != LOCK_VERSION or actual.get(new) != source
            or installed.get('name') != '@deepseek-ai/dsh-office-kit'
            or installed.get('version') != LOCK_VERSION or sha(prefix / OFFICE_TARGET) != OFFICE_MODULE_SHA):
        raise ValueError('Office replacement package/source identity differs')
    patch_hash = canonical_sha(root / 'runtime/patches' / OFFICE_PATCH)
    original_test = 'runtime/tests/office-converter-lazy.test.mjs'
    if (patch_hash != '6c72bebc7e9150bbe2ca9aa3af24c0605fa9270926203c89fb9f76873d2fc33e'
            or canonical_sha(root / original_test) != '0cfd6739f5b56581db58e59a45ad52a1bba60d47d1993acecda362d7ad0a753f'
            or canonical_sha(root / OFFICE_FIXTURE) != OFFICE_FIXTURE_SHA):
        raise ValueError('Office original/adapted contract changed')
    return {'kind': 'versioned-replacement', 'contract': OFFICE_CONTRACT,
            'oldPackageAbsent': '@deepseek-ai/dsh-office-to-pdf',
            'package': installed['name'], 'version': LOCK_VERSION,
            'module': OFFICE_TARGET, 'moduleSha256': OFFICE_MODULE_SHA,
            'packageJsonSha256': sha(prefix / new / 'package.json'),
            'resolved': source['resolved'], 'integrity': source['integrity'],
            'originalTest': original_test, 'originalTestSha256': canonical_sha(root / original_test)}


def office_implementation_inputs(root=ROOT):
    paths = ['runtime/lib/engine_patch_decisions.py', 'runtime/lib/engine_source.py',
             'runtime/sources/deepseek-harness/patches-alpha2/record-office-retirement-candidate.py']
    return {name: canonical_sha(Path(root) / name) for name in paths}


def office_url_key(url, windows=None):
    from urllib.parse import unquote
    value = unquote(url)
    return value.lower() if (os.name == 'nt' if windows is None else windows) else value


def office_measurement(mode):
    return {'mode': mode, 'resolves': 0 if mode == 'precancel' else 1 if mode == 'memo' else 2,
            'loads': 0 if mode == 'precancel' else 1, 'sourceReads': 0, 'slots': 0, 'factoryCalls': 0}


def office_markers(output, marker):
    rows = re.findall(r'^(?:# )+REVIEWED_OFFICE_' + marker + r' (.+)$', output, re.MULTILINE)
    if len(rows) != 1:
        raise ValueError('Office missing or duplicate ' + marker + ' marker')
    return json.loads(rows[0])


def validate_office_retirement(row, prefix, identity, root=ROOT):
    replacement = office_replacement_identity(prefix, root)
    evidence = row['evidence']
    if (row['patch'] != OFFICE_PATCH or row['status'] != 'upstream-satisfied'
            or row['patchSha256'] != canonical_sha(root / 'runtime/patches' / OFFICE_PATCH)
            or row['testSha256'] != OFFICE_FIXTURE_SHA or row['replacement'] != replacement
            or evidence['identity'] != identity or evidence['replacement'] != replacement
            or evidence['nodeVersion'] != 'v24.22.3' or set(evidence['runs']) != set(OFFICE_MODES)):
        raise ValueError('Office retirement identity/status differs')
    if (evidence.get('inputsBefore') != evidence.get('inputsAfter')
            or evidence.get('inputsBefore') != {
                'moduleSha256': OFFICE_MODULE_SHA, 'testSha256': OFFICE_FIXTURE_SHA,
                'patchSha256': row['patchSha256'],
                'originalTestSha256': replacement['originalTestSha256'],
                'implementationSha256': office_implementation_inputs(root)}
            or evidence.get('nodeSha256') != evidence.get('nodeSha256After')
            or not re.fullmatch(r'[0-9a-f]{64}', evidence.get('nodeSha256', ''))):
        raise ValueError('Office executed input binding differs')
    for mode, expected in OFFICE_MODES.items():
        run = evidence['runs'][mode]
        command = ['node', '--test-reporter=tap', '--input-type=module', '-']
        if (run['command'] != command or run['returnCode'] != 0
                or run['outputSha256'] != hashlib.sha256(run['output'].encode()).hexdigest()
                or run['stderrSha256'] != hashlib.sha256(run['stderr'].encode()).hexdigest()
                or tap_counts(run['output']) != {'tests': expected, 'pass': expected, 'fail': 0, 'skipped': 0, 'cancelled': 0, 'todo': 0}
                or office_markers(run['output'], 'MEASURE') != office_measurement(mode)
                or office_markers(run['output'], 'HOOK') != {'targetHookHits': 1}
                or any(s in run['output'] + run['stderr'] for s in ('unhandledRejection', 'uncaughtException'))):
            raise ValueError('Office executed regression differs or did not pass: ' + mode)
    return {'verified': True, 'reason': row['reason']}


def record_office_retirement(prefix, node, identity, root, work):
    """Execute the actual pristine replacement module; no engine overlays/patches."""
    replacement = office_replacement_identity(prefix, root)
    version = subprocess.check_output([str(node), '--version'], text=True).strip()
    if version != 'v24.22.3':
        raise ValueError('Office retirement requires exact Node24.22.3')
    row = {'patch': OFFICE_PATCH, 'status': 'upstream-satisfied',
           'reason': 'Alpha.2 OfficeKit actual public lazy/preabort replacement satisfies the original converter import contract; no native conversion or OH composition claim',
           'patchSha256': canonical_sha(root / 'runtime/patches' / OFFICE_PATCH),
           'testSha256': OFFICE_FIXTURE_SHA, 'replacement': replacement,
           'evidence': {'identity': identity, 'replacement': replacement,
                        'nodeVersion': version, 'nodeSha256': sha(Path(node)), 'runs': {}}}
    execution_inputs = {'moduleSha256': sha(prefix / OFFICE_TARGET),
        'testSha256': canonical_sha(root / OFFICE_FIXTURE), 'patchSha256': row['patchSha256'],
        'originalTestSha256': replacement['originalTestSha256'],
        'implementationSha256': office_implementation_inputs(root)}
    row['evidence']['inputsBefore'] = execution_inputs
    node_before = sha(Path(node))
    from urllib.parse import unquote
    target_url = (prefix / OFFICE_TARGET).as_uri()
    for mode in OFFICE_MODES:
        private = work / mode
        private.mkdir()
        # A load hook delegates original bytes and counts only the exact target.
        script = ("import{registerHooks}from'node:module';const target=" + json.dumps(office_url_key(target_url))
                  + ";const key=u=>process.platform==='win32'?decodeURIComponent(u).toLowerCase():decodeURIComponent(u);let hits=0;registerHooks({load(u,c,next){if(key(u)===target)hits++;return next(u,c);}});"
                  + 'process.env.OFFICE_PREFIX=' + json.dumps(str(prefix)) + ';'
                  + 'process.env.OFFICE_PROBE_MODE=' + json.dumps(mode) + ';'
                  + 'process.env.REVIEWED_OFFICE_WORK=' + json.dumps(str(private)) + ';'
                  + 'await import(' + json.dumps((root / OFFICE_FIXTURE).as_uri()) + ');'
                  + "process.on('exit',()=>{console.log('# REVIEWED_OFFICE_HOOK '+JSON.stringify({targetHookHits:hits}));if(hits!==1)process.exitCode=1;});")
        environment = {k: v for k, v in os.environ.items() if k.upper() in {'PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'LANG', 'LC_ALL'}}
        environment.update(TEMP=str(private), TMP=str(private), TMPDIR=str(private))
        command = ['node', '--test-reporter=tap', '--input-type=module', '-']
        run = subprocess.run([str(node), *command[1:]], input=script, cwd=private, env=environment,
                             capture_output=True, text=True, encoding='utf-8', timeout=120)
        row['evidence']['runs'][mode] = {'command': command, 'returnCode': run.returncode,
            'output': run.stdout, 'stderr': run.stderr,
            'outputSha256': hashlib.sha256(run.stdout.encode()).hexdigest(),
            'stderrSha256': hashlib.sha256(run.stderr.encode()).hexdigest()}
    row['evidence']['inputsAfter'] = {'moduleSha256': sha(prefix / OFFICE_TARGET),
        'testSha256': canonical_sha(root / OFFICE_FIXTURE),
        'patchSha256': canonical_sha(root / 'runtime/patches' / OFFICE_PATCH),
        'originalTestSha256': canonical_sha(root / replacement['originalTest']),
        'implementationSha256': office_implementation_inputs(root)}
    row['evidence']['nodeSha256After'] = sha(Path(node))
    if sha(Path(node)) != node_before:
        raise ValueError('Office Node binary changed during execution')
    validate_office_retirement(row, prefix, identity, root)
    return row


def validate_retirement(document, prefix, root=ROOT):
    """Validate the registry against the pristine lock prefix before any overlay.

    Status is forced per patch: RETIREMENT_TESTS rows can only be
    upstream-satisfied, RETIREMENT_PENDING rows can only be pending-manual-review.
    Pending rows verify as False and are never consumable.
    """
    identity = lock_identity(prefix, root)
    if document.get('schema') != 3 or document.get('identity') != identity:
        raise ValueError('Retirement registry identity differs')
    if document.get('newline') != 'LF':
        raise ValueError('Retirement registry must declare LF newline policy')
    result = {}
    for row in document['retirements']:
        name = row['patch']
        if name not in RETIREMENT_ORDER + [OFFICE_PATCH] or name in result:
            raise ValueError('Invalid or duplicate retirement entry')
        status = row['status']
        if name == OFFICE_PATCH:
            result[name] = validate_office_retirement(row, prefix, identity, root)
            continue
        if name in RETIREMENT_TESTS:
            if status != 'upstream-satisfied':
                raise ValueError('Retirement test patch has a non-upstream-satisfied status')
            test, expected = RETIREMENT_TESTS[name]
            command = ['node', '--test', '--test-isolation=none', '--test-reporter=tap', test]
            evidence = row['evidence']
            if (row['patchSha256'] != canonical_sha(root / 'runtime/patches' / name)
                    or row['testSha256'] != canonical_sha(root / test)
                    or evidence['identity'] != identity
                    or evidence['patchSha256'] != row['patchSha256']
                    or evidence['testSha256'] != row['testSha256']
                    or evidence['command'] != command
                    or evidence['returnCode'] != 0
                    or not supported_node(evidence['nodeVersion'][1:])
                    or evidence['outputSha256'] != hashlib.sha256(evidence['output'].encode()).hexdigest()
                    or evidence['stderrSha256'] != hashlib.sha256(evidence['stderr'].encode()).hexdigest()
                    or tap_counts(evidence['output']) != {'tests': expected, 'pass': expected, 'fail': 0, 'skipped': 0, 'cancelled': 0, 'todo': 0}):
                raise ValueError('Retirement regression evidence differs or did not pass')
            result[name] = {'verified': True, 'reason': row['reason']}
            continue
        if status != 'pending-manual-review':
            raise ValueError('Pending retirement has an invalid status')
        evidence = row['evidence']
        investigation = evidence.get('investigation')
        if (evidence.get('test') is not None or evidence.get('expectedTests') not in (None, 0)
                or evidence.get('returnCode') is not None or evidence.get('output') is not None
                or investigation is None or investigation.get('schema') != 1
                or investigation.get('patch') != name
                or row['patchSha256'] != canonical_sha(root / 'runtime/patches' / name)):
            raise ValueError('Pending retirement evidence differs')
        # Investigation proves only target disappearance; the original invariants
        # are unproven, so this row verifies as False and cannot be consumed.
        result[name] = {'verified': False,
                        'reason': 'Pending manual review: target disappeared, original invariants unproven'}
    if set(result) not in (set(RETIREMENT_ORDER), set(RETIREMENT_ORDER) | {OFFICE_PATCH}):
        raise ValueError('Retirement registry incomplete')
    return result


def record_retirement(prefix, node='node', evidence_out=RETIREMENT, root=ROOT,
                      investigation_path=None, include_office=False, office_work=None):
    """Execute the reviewed regressions on the pristine lock tree and record
    why each retired patch no longer needs a port. Evidence only after validation."""
    prefix = Path(prefix).resolve(strict=True)
    destination = Path(evidence_out)
    if destination.resolve().is_relative_to(prefix):
        raise ValueError('Evidence output must be outside the immutable prefix')
    if investigation_path is None:
        investigation_path = root / 'runtime/sources/deepseek-harness/patches-alpha2/agent-team-input-recovery-investigation.json'
    investigation = json.loads(Path(investigation_path).read_text(encoding='utf-8'))
    identity = lock_identity(prefix, root)
    env = dict(os.environ, DSH_PREFIX=str(prefix), DSH_TEST_PREFIX=str(prefix))
    node_version = subprocess.check_output([node, '--version'], text=True).strip()
    if not supported_node(node_version.lstrip('v')):
        raise ValueError('Node %s is not an engine-supported version' % node_version)
    document = {'schema': 3, 'identity': identity, 'newline': 'LF', 'retirements': []}
    if include_office:
        if office_work is None or not Path(office_work).is_absolute():
            raise ValueError('Office evidence requires explicit absolute fresh work')
        office_work = Path(office_work).resolve()
        if (office_work.exists() or office_work.is_relative_to(prefix) or prefix.is_relative_to(office_work)
                or office_work.is_relative_to(root.resolve())):
            raise ValueError('Office evidence work must be fresh, external and disjoint')
        office_work.mkdir(parents=True)
    for name in RETIREMENT_ORDER:
        if name in RETIREMENT_TESTS:
            test, expected = RETIREMENT_TESTS[name]
            command = ['node', '--test', '--test-isolation=none', '--test-reporter=tap', test]
            run = subprocess.run([node, *command[1:]], cwd=root, env=env, capture_output=True, text=True, encoding='utf-8', timeout=120)
            if run.returncode != 0:
                raise ValueError('Retirement regression failed: ' + run.stdout + run.stderr)
            row = {'patch': name, 'status': 'upstream-satisfied',
                   'reason': 'Unpatched alpha.2 npm lock tree passes the reviewed regression; the patch adds nothing the lock tree lacks',
                   'patchSha256': canonical_sha(root / 'runtime/patches' / name), 'testSha256': canonical_sha(root / test),
                   'consumerNote': 'Pending composition consumption: the registry is recorded but NOT yet consumed by the composition gate; formal retirement is not complete until that gate consumes this row.'}
            row['evidence'] = {'identity': identity, 'patchSha256': row['patchSha256'], 'testSha256': row['testSha256'],
                'nodeVersion': node_version, 'command': command, 'returnCode': run.returncode,
                'output': run.stdout, 'outputSha256': hashlib.sha256(run.stdout.encode()).hexdigest(),
                'stderr': run.stderr, 'stderrSha256': hashlib.sha256(run.stderr.encode()).hexdigest()}
        else:
            row = {'patch': name, 'status': 'pending-manual-review',
                   'reason': 'Package renamed dsh-experimental-agent-team -> dsh-agent-team and rewritten; investigation proves only target disappearance, NOT the original inherited-prefix/claimed/settlement/cold-resume invariants',
                   'patchSha256': canonical_sha(root / 'runtime/patches' / name),
                   'consumerNote': 'NOT consumable: pending manual review; the composition gate must not skip this patch on this evidence. Old patch file stays for history.'}
            row['evidence'] = {'test': None, 'expectedTests': 0, 'investigation': investigation}
        document['retirements'].append(row)
    if include_office:
        document['retirements'].append(record_office_retirement(prefix, node, identity, root, office_work))
    validate_retirement(document, prefix, root)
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
