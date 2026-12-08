#!/usr/bin/env python3
"""Finite public dsh-tools intrinsic and pair-binding stages, strict memory overlay.
No prefix writes. Four CLI paths must be absolute; work/report outside prefix.
Each original gets its own complete predecessor state and precise negative control.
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
CASES = ('intrinsic-source', 'rule-pair-fields', 'local-intrinsic-identity')
FIXTURE = 'reviewed-tool-schema-intrinsics.test.mjs'
INDEX = 'node_modules/@deepseek-ai/dsh-tools/lib/index.js'
CHECKER = 'node_modules/@deepseek-ai/dsh-tools/lib/shared-DGx6D7zk.js'
OLD_CHECKER = 'node_modules/@deepseek-ai/dsh-tools/lib/shared-DTdn5dXO.js'
DIAGNOSTIC = 'schema.items is not supported on type "integer"'


def load(path):
    spec = importlib.util.spec_from_file_location('reviewed_schema_chain', path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def fingerprint(prefix):
    files = {p.relative_to(prefix).as_posix(): sha(p) for p in sorted(prefix.rglob('*')) if p.is_file()}
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(), files


def inputs(node):
    chain = load(HERE / 'list-patch-drift.py')
    paths = {Path(__file__).resolve(), node, HERE / FIXTURE,
             HERE / 'list-patch-drift.py', HERE / 'port-map.txt', REPO / 'runtime/lib/rtbuild.py',
             REPO / 'runtime/patches/series', REPO / 'runtime/patches/pins.json',
             REPO / 'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json'}
    paths.update((REPO / 'runtime/patches').glob('*.diff'))
    paths.update(chain.load_ports(HERE / 'port-map.txt', REPO).values())
    paths.update(HERE / ('tool-schema-' + case + '-alpha2.diff') for case in CASES)
    return {str(p): sha(p) for p in sorted(paths)}


def environment():
    allowed = {'PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP', 'LANG', 'LC_ALL'}
    return {k: v for k, v in os.environ.items() if k.upper() in allowed}


def counts(output):
    result = {}
    for key in ('tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'):
        matches = re.findall(r'^# ' + key + r' (\d+)\s*$', output, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError('Missing/duplicate TAP count: ' + key)
        result[key] = int(matches[0])
    return result


SEMANTICS_TEST = 'public JSON schema semantics preserve local/foreign plain values and reject decorations/prototypes'
PAIR_TEST = 'keyword pair binding does not invoke the inner pair iterator'
IDENTITY_TEST = 'local intrinsic identity avoids native source reflection'
NATIVE_TEMPLATE = '`function ${name}() { [native code] }`'
NATIVE_TERNARY = '(name === "Object" ? "function Object() { [native code] }" : "function Array() { [native code] }")'
IDENTITY_CLAUSE = 'constructor === (name === "Object" ? Object : Array) || '
PAIR_BEFORE = 'const [key, types] of KEYWORD_TYPES'
PAIR_AFTER = 'const { 0: key, 1: types } of KEYWORD_TYPES'


def accepted(run, case, arm):
    equivalent = case == 'intrinsic-source'
    fails = 0 if arm == 'fixed' or equivalent and arm == 'baseline' else 1
    expected_tests = 1 if equivalent else 2
    failed_name = SEMANTICS_TEST if equivalent else PAIR_TEST if case == 'rule-pair-fields' else IDENTITY_TEST
    basic = (not run.get('error') and run.get('exitCode') == fails
             and run.get('counts') == {'tests': expected_tests, 'pass': expected_tests - fails, 'fail': fails,
                                       'cancelled': 0, 'skipped': 0, 'todo': 0}
             and run.get('moduleHookHits') == {'index': 1, 'checker': 1}
             and run.get('failedTests') == ([failed_name] if fails else []))
    if equivalent:
        return basic and run.get('measurement') is None
    measure = run.get('measurement', {})
    kind = 'pair-iterator' if case == 'rule-pair-fields' else 'function-source'
    calls = measure.get('calls')
    return basic and measure.get('kind') == kind and isinstance(calls, int) and not isinstance(calls, bool) and (calls > 0 if fails else calls == 0)


def source_shapes(case, before, fixed):
    tokens = ((NATIVE_TEMPLATE, NATIVE_TERNARY) if case == 'intrinsic-source' else
              (PAIR_BEFORE, PAIR_AFTER) if case == 'rule-pair-fields' else
              ('&& Function.prototype.toString.call(constructor) === ' + NATIVE_TERNARY,
               '&& (' + IDENTITY_CLAUSE + 'Function.prototype.toString.call(constructor) === ' + NATIVE_TERNARY + ')'))
    if before.count(tokens[0]) != 1 or fixed.count(tokens[1]) != 1:
        raise ValueError('Source-stage contract changed: ' + case)
    if before.replace(tokens[0], tokens[1], 1) != fixed:
        raise ValueError('Candidate changes more than its exact original transformation: ' + case)
    return {'beforeTokenOccurrences': 1, 'fixedTokenOccurrences': 1, 'exactSingleTransformation': True}


def negative_source(case, before, fixed):
    if case == 'intrinsic-source':
        old, new = 'function Object() { [native code] }', 'function Wrong() { [native code] }'
    elif case == 'rule-pair-fields':
        old, new = PAIR_AFTER, PAIR_BEFORE
    else:
        old = '&& (' + IDENTITY_CLAUSE + 'Function.prototype.toString.call(constructor) === ' + NATIVE_TERNARY + ')'
        new = '&& Function.prototype.toString.call(constructor) === ' + NATIVE_TERNARY
    if fixed.count(old) != 1:
        raise ValueError('Negative control token must match exactly once: ' + case)
    negative = fixed.replace(old, new, 1)
    if case != 'intrinsic-source' and negative != before:
        raise ValueError('Reversible negative must exactly equal same-stage baseline')
    return negative, {'editMatches': 1, 'equalsBaseline': negative == before,
                      'purpose': 'corrupt native literal' if case == 'intrinsic-source' else 'exact candidate reversion'}


def check_candidate(candidate, original):
    source, port = original.read_bytes(), candidate.read_bytes()
    expected = source.replace(OLD_CHECKER.encode(), CHECKER.encode())
    if source.count(OLD_CHECKER.encode()) != 2 or port != expected:
        raise ValueError('Candidate must preserve original hunk bytes and only rename headers')


def script_for(prefix, overlay, case):
    modules = {unquote((prefix / rel).as_uri()).casefold(): {
        'format': 'commonjs' if rel.endswith('.cjs') else 'module', 'source': text}
        for rel, text in overlay.items() if rel.endswith(('.js', '.mjs', '.cjs'))}
    targets = {label: unquote((prefix / rel).as_uri()).casefold() for label, rel in [('index', INDEX), ('checker', CHECKER)]}
    return ("import {registerHooks} from 'node:module';\nconst modules=" + json.dumps(modules) + ';\n'
            + 'const targets=' + json.dumps(targets) + ';const hits={index:0,checker:0};const loaded=new Set();\n'
            + "registerHooks({load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();"
              "if(Object.hasOwn(modules,key)){loaded.add(key);for(const [label,wanted] of Object.entries(targets))if(key===wanted)hits[label]++;"
              "return {...modules[key],shortCircuit:true};}return next(url,ctx);}});\n"
            + 'process.env.REVIEWED_SCHEMA_INDEX=' + json.dumps((prefix / INDEX).as_uri()) + ';\n'
            + 'process.env.REVIEWED_SCHEMA_CASE=' + json.dumps(case) + ';\n'
            + 'await import(' + json.dumps((HERE / FIXTURE).as_uri()) + ');\n'
            + "process.on('exit',()=>{console.log('# REVIEWED_INTRINSIC_HOOK '+JSON.stringify({moduleHookHits:hits,loadedOverlayUrls:[...loaded]}));"
              "if(hits.index!==1||hits.checker!==1)process.exitCode=1;});\n")


def execute(node, script, work, timeout, syntax=False):
    argv = [str(node), *(['--check'] if syntax else ['--test-reporter=tap']), '--input-type=module', '-']
    try:
        run = subprocess.run(argv, input=script, encoding='utf-8', errors='replace', capture_output=True,
                             cwd=work, env=environment(), timeout=timeout)
        result = {'argv': argv, 'scriptSha256': hashlib.sha256(script.encode()).hexdigest(),
                  'exitCode': run.returncode, 'stdout': run.stdout, 'stderr': run.stderr}
        if not syntax:
            try:
                result['counts'] = counts(run.stdout)
                for marker, destination in [('HOOK', None), ('MEASURE', 'measurement')]:
                    evidence = re.findall(r'^(?:# )+REVIEWED_INTRINSIC_' + marker + r' (.+)$', run.stdout, re.MULTILINE)
                    if len(evidence) > 1 or marker == 'HOOK' and len(evidence) != 1:
                        raise ValueError('Missing/duplicate intrinsic ' + marker + ' evidence')
                    if not evidence:
                        continue
                    payload = json.loads(evidence[0])
                    if destination:
                        result[destination] = payload
                    else:
                        result.update(payload)
                result['failedTests'] = re.findall(r'^not ok \d+ - (.+)$', run.stdout, re.MULTILINE)
            except ValueError as error:
                result['error'] = str(error)
        return result
    except subprocess.TimeoutExpired:
        return {'argv': argv, 'exitCode': None, 'error': 'test timeout'}


def validate(prefix, node, work, timeout):
    chain = load(HERE / 'list-patch-drift.py')
    rt = chain.load_rtbuild(REPO)
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    candidates = {}
    for case in CASES:
        original = 'tool-schema-' + case + '.diff'
        candidate = (HERE / ('tool-schema-' + case + '-alpha2.diff')).resolve(strict=True)
        check_candidate(candidate, REPO / 'runtime/patches' / original)
        if original in ports and ports[original] != candidate:
            raise ValueError('Registered candidate disagrees with reviewed manifest')
        ports[original] = candidate
        candidates[case] = candidate
    results = []
    for case in CASES:
        original = 'tool-schema-' + case + '.diff'
        before = {}
        rows = chain.walk(rt, REPO, prefix, 'ohos', ports=ports, stop_before=original,
                          strict_ports=True, overlay_out=before)
        parsed = rt.parse_unified_diff(candidates[case].read_text(encoding='utf-8'))
        if len(parsed) != 1 or parsed[0][0] != CHECKER or len(parsed[0][1]) != 1:
            raise ValueError('Expected exactly the original single checker hunk')
        for rel in [INDEX, CHECKER]:
            if rel not in before:
                before[rel] = (prefix / rel).read_text(encoding='utf-8', errors='surrogateescape')
        if './shared-DGx6D7zk.js' not in before[INDEX] or 'assertSupportedJsonSchema' not in before[INDEX]:
            raise ValueError('Public index/checker mapping changed')
        fixed = dict(before)
        fixed[CHECKER] = rt.apply_hunks(before[CHECKER], parsed[0][1], candidates[case].name)
        shapes = source_shapes(case, before[CHECKER], fixed[CHECKER])
        negative = dict(fixed)
        negative[CHECKER], negative_edit = negative_source(case, before[CHECKER], fixed[CHECKER])
        syntax = execute(node, fixed[CHECKER], work, timeout, syntax=True)
        arms = {arm: execute(node, script_for(prefix, overlay, case), work, timeout)
                for arm, overlay in [('baseline', before), ('fixed', fixed), ('negative', negative)]}
        results.append({'case': case, 'original': original, 'candidateSha256': sha(candidates[case]),
                        'fixtureSha256': sha(HERE / FIXTURE), 'predecessors': rows,
                        'sourceShape': shapes, 'negativeEdit': negative_edit,
                        'baselineRole': 'semantically equivalent source optimization' if case == 'intrinsic-source' else 'same-stage mechanism differential',
                        'overlaySha256': {r: hashlib.sha256(s.encode()).hexdigest() for r, s in fixed.items()},
                        'instrumentation': 'none: whole public modules; negative control changes only documented exact token',
                        'syntax': syntax, 'arms': arms,
                        'passed': syntax['exitCode'] == 0 and all(accepted(run, case, arm) for arm, run in arms.items())})
    return {'cases': results, 'passed': len(results) == 3 and all(row['passed'] for row in results)}


def absolute(value):
    result = Path(value)
    if not result.is_absolute():
        raise argparse.ArgumentTypeError('Absolute path required')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'report', 'work-dir'):
        parser.add_argument('--' + name, type=absolute, required=True)
    parser.add_argument('--timeout', type=float, default=60)
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve(strict=True)
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0 or report.is_relative_to(prefix) or work.is_relative_to(prefix):
        parser.error('Positive timeout and outputs outside prefix required')
    document = {'schema': 1, 'scope': 'Finite desktop public schema semantics and exact intrinsic/pair mechanisms; no device/runtime/performance magnitude claim',
                'prefix': str(prefix), 'repo': str(REPO), 'passed': False}
    before_hash, before = fingerprint(prefix)
    document['prefixBeforeSha256'] = before_hash
    input_before = None
    try:
        input_before = inputs(node)
        document['inputsBeforeSha256'] = input_before
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires 0.2.3-alpha.2 prefix')
        work.mkdir(parents=True, exist_ok=True)
        document['validation'] = validate(prefix, node, work, args.timeout)
    except (Exception, SystemExit) as error:
        document['error'] = str(error)
    finally:
        after_hash, after = fingerprint(prefix)
        document['prefixAfterSha256'] = after_hash
        document['prefixUnchanged'] = before == after
        document['changedPaths'] = [p for p in sorted(before.keys() | after.keys()) if before.get(p) != after.get(p)]
        try:
            input_after = inputs(node)
            document['inputsAfterSha256'] = input_after
            document['inputsUnchanged'] = input_before is not None and input_before == input_after
        except (Exception, SystemExit) as error:
            document['inputsUnchanged'] = False
            document['inputHashError'] = str(error)
    document['passed'] = (not document.get('error') and document['prefixUnchanged'] and document['inputsUnchanged']
                          and document.get('validation', {}).get('passed', False))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(document, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'passed': document['passed'], 'prefixUnchanged': document['prefixUnchanged'], 'report': str(report)}))
    return 0 if document['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
