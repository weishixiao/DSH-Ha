#!/usr/bin/env python3
"""Read-only, strict predecessor-state validation of reviewed runtime ports.

Requires Node with module.registerHooks (Node 22.15+). All four path arguments
must be absolute. The report and work directory must be outside the prefix.
No prefix writes, staged tests, junctions, or inherited test prefix. Credentials
public tests use synthetic grant records in temporary directories under work.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
CASES = {
    'loader-entry-lifecycle': ('zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-loader-entry-lifecycle.diff', 6, 4),
    'input-trigger-source-recovery': ('input-trigger-source-recovery.diff', 4, 2),
    'credentials-record-own-key': ('zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-credentials-record-own-key.diff', 3, 1),
    'web-preset-save-freshness': ('web-preset-save-freshness.diff', 5, 2),
}


def load_chain():
    spec = importlib.util.spec_from_file_location('reviewed_ui_chain', HERE / 'list-patch-drift.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fingerprint(prefix):
    """Hash relative names and every file's bytes; detect additions/removals too."""
    result = {}
    for path in sorted(prefix.rglob('*')):
        if path.is_file():
            digest = hashlib.sha256()
            with path.open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(block)
            result[path.relative_to(prefix).as_posix()] = digest.hexdigest()
    aggregate = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return aggregate, result


def counts(output):
    values = {}
    for key in ('tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'):
        matches = re.findall(r'^# ' + key + r' (\d+)\s*$', output, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError('Missing or duplicate TAP count: ' + key)
        values[key] = int(matches[0])
    return values


def accepted(run, expected, baseline_failures=0):
    values = run.get('counts', {})
    return ('LOADER_HOOK_MISS' not in run.get('stderr', '')
            and run.get('exitCode') == (1 if baseline_failures else 0)
            and values == {'tests': expected, 'pass': expected - baseline_failures,
                           'fail': baseline_failures, 'cancelled': 0, 'skipped': 0, 'todo': 0})


def baseline_accepted(name, run, expected, failures):
    if not accepted(run, expected, failures):
        return False
    if name != 'credentials-record-own-key':
        return True
    # A first-case loader/fixture failure is not evidence of the comparator bug.
    title = 'public credential reconcile notifies changed own __proto__ JSON field'
    output = run.get('stdout', '')
    failed = re.findall(r'^not ok (\d+) - (.+)$', output, re.MULTILINE)
    block = re.search(r'^not ok 1 - ' + re.escape(title) + r'\r?\n(.*?)(?=^  \.\.\.)',
                      output, re.MULTILINE | re.DOTALL)
    return (failed == [('1', title)] and block is not None
            and 'record change notification is independent of successful read/durability' in block[1]
            and re.search(r"^  code: ['\"]?ERR_ASSERTION['\"]?\s*$", block[1], re.MULTILINE) is not None
            and re.search(r"^  name: ['\"]?AssertionError['\"]?\s*$", block[1], re.MULTILINE) is not None
            and re.search(r"^  operator: ['\"]?deepStrictEqual['\"]?\s*$", block[1], re.MULTILINE) is not None)


def script_for(name, prefix, overlay, test):
    if name not in ('loader-entry-lifecycle', 'credentials-record-own-key'):
        relative = ('node_modules/@deepseek-ai/dsh-client-ui-input-trigger/lib/client.js'
                    if name == 'input-trigger-source-recovery' else
                    'node_modules/@deepseek-ai/dsh-client-ui-agent-preset/lib/client.js')
        text = test.read_text(encoding='utf-8')
        anchor = "readFileSync(bundle, 'utf8')"
        if text.count(anchor) != 1:
            raise ValueError('Browser test source-read contract changed')
        return text.replace(anchor, json.dumps(overlay[relative], ensure_ascii=True))
    # Resolve URLs case-insensitively on Windows; assert that the candidate module
    # really came through the hook, avoiding an accidentally pristine import.
    modules = {unquote((prefix / rel).as_uri()).casefold(): text
               for rel, text in overlay.items() if rel.endswith(('.js', '.mjs'))}
    target = ('node_modules/@deepseek-ai/cordis-plugin-loader/lib/index.js'
              if name == 'loader-entry-lifecycle' else
              'node_modules/@deepseek-ai/dsh-credentials-local/lib/index.js')
    candidate_url = unquote((prefix / target).as_uri()).casefold()
    return ("import { registerHooks } from 'node:module';\n"
            + 'const modules = ' + json.dumps(modules, ensure_ascii=True) + ';\n'
            + 'const wanted = ' + json.dumps(candidate_url) + '; let hits = 0;\n'
            + "registerHooks({load(url, context, next) { const key=decodeURIComponent(url).toLowerCase();"
              "if(Object.hasOwn(modules,key)){if(key===wanted)hits++;"
              "return {format:'module',shortCircuit:true,source:modules[key]};}return next(url,context);}});\n"
            + 'await import(' + json.dumps(test.as_uri()) + ');\n'
            + "process.on('exit',()=>{if(hits!==1){console.error('LOADER_HOOK_MISS',hits);process.exitCode=1;}});\n")


def execute(node, script, prefix, work, timeout):
    env = dict(os.environ)
    for key in ('DSH_PREFIX', 'DSH_TEST_PREFIX', 'NODE_OPTIONS', 'NODE_V8_COVERAGE', 'NODE_COMPILE_CACHE'):
        env.pop(key, None)
    temporary = work / 'synthetic-test-storage'
    temporary.mkdir(parents=True, exist_ok=True)
    if not temporary.resolve().is_relative_to(work.resolve()):
        raise ValueError('Synthetic storage escapes private work directory')
    env.update(DSH_PREFIX=str(prefix), DSH_TEST_PREFIX=str(prefix),
               TMP=str(temporary), TEMP=str(temporary), TMPDIR=str(temporary))
    try:
        run = subprocess.run([str(node), '--test-reporter=tap', '--input-type=module', '-'],
                             input=script, encoding='utf-8', errors='replace',
                             capture_output=True, cwd=work, env=env, timeout=timeout)
        result = {'exitCode': run.returncode, 'stdout': run.stdout, 'stderr': run.stderr}
        try:
            result['counts'] = counts(run.stdout)
        except ValueError as error:
            result['error'] = str(error)
        return result
    except subprocess.TimeoutExpired:
        return {'exitCode': None, 'error': 'test timeout', 'timeoutSeconds': timeout}


def validate(prefix, node, work, timeout, selected):
    chain = load_chain()
    rt = chain.load_rtbuild(REPO)
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    rows = []
    for name in selected:
        original, expected, baseline_failures = CASES[name]
        candidate = ports[original]
        overlay = {}
        predecessors = chain.walk(rt, REPO, prefix, 'ohos', ports=ports,
                                  strict_ports=True, stop_before=original, overlay_out=overlay)
        parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
        if not parsed or any(not hunks for _, hunks in parsed):
            raise ValueError('Empty candidate: ' + str(candidate))
        targets = [relative for relative, _ in parsed]
        if len(targets) != len(set(targets)):
            raise ValueError('Repeated candidate target')
        for relative, _ in parsed:
            if relative not in overlay:
                overlay[relative] = (prefix / relative).read_text(encoding='utf-8', errors='surrogateescape')
        test = REPO / 'runtime/tests' / (name + '.test.mjs')
        baseline = execute(node, script_for(name, prefix, overlay, test), prefix, work, timeout)
        for relative, hunks in parsed:
            overlay[relative] = rt.apply_hunks(overlay[relative], hunks, candidate.name)
        fixed = execute(node, script_for(name, prefix, overlay, test), prefix, work, timeout)
        rows.append({'name': name, 'original': original, 'candidate': str(candidate),
                     'candidateSha256': hashlib.sha256(candidate.read_bytes()).hexdigest(),
                     'test': str(test), 'testSha256': hashlib.sha256(test.read_bytes()).hexdigest(),
                     'predecessors': predecessors, 'baseline': baseline, 'fixed': fixed,
                     'proofScope': ('Synthetic public modifyRecord/readRecord reconcile, disk durability, restart and notification; no real user credentials, watcher, Host or browser proof'
                                    if name == 'credentials-record-own-key' else
                                    'Original public lifecycle/controller fixture; no browser or device proof'),
                     'passed': baseline_accepted(name, baseline, expected, baseline_failures) and accepted(fixed, expected)})
    return rows


def absolute(value):
    path = Path(value)
    if not path.is_absolute():
        raise argparse.ArgumentTypeError('Absolute path required')
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'report', 'work-dir'):
        parser.add_argument('--' + name, type=absolute, required=True)
    parser.add_argument('--timeout', type=float, default=60)
    parser.add_argument('--patch', choices=tuple(CASES), action='append')
    args = parser.parse_args(argv)
    prefix = args.prefix.resolve(strict=True)
    node = args.node.resolve(strict=True)
    report = args.report.resolve()
    work = args.work_dir.resolve()
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if report.is_relative_to(prefix) or work.is_relative_to(prefix):
        parser.error('Report and work directory must be outside prefix')
    document = {'schema': 1, 'prefix': str(prefix), 'node': str(node), 'repo': str(REPO),
                'passed': False, 'prefixUnchanged': False, 'cases': []}
    before_hash, before = fingerprint(prefix)
    document['prefixBeforeSha256'] = before_hash
    try:
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires pristine 0.2.3-alpha.2 prefix')
        document['dshVersion'] = version
        work.mkdir(parents=True, exist_ok=True)
        document['cases'] = validate(prefix, node, work, args.timeout, args.patch or list(CASES))
    except (Exception, SystemExit) as error:
        document['error'] = str(error)
    finally:
        after_hash, after = fingerprint(prefix)
        document['prefixAfterSha256'] = after_hash
        document['prefixUnchanged'] = before == after
        document['changedPaths'] = [p for p in sorted(before.keys() | after.keys()) if before.get(p) != after.get(p)]
    document['passed'] = (not document.get('error') and document['prefixUnchanged']
                          and bool(document['cases']) and all(row['passed'] for row in document['cases']))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(document, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': document['passed'], 'prefixUnchanged': document['prefixUnchanged'],
                      'report': str(report)}))
    return 0 if document['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
