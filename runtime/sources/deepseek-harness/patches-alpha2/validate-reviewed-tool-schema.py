#!/usr/bin/env python3
"""Finite public dsh-tools keyword-allocation acceptance, strict memory overlay.
No prefix writes. Four CLI paths must be absolute; work/report outside prefix.
Both baseline and fixed run one public-API test: baseline entries=1, fixed=0.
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
ORIGINAL = 'tool-schema-keyword-types.diff'
CANDIDATE = 'tool-schema-keyword-types-alpha2.diff'
FIXTURE = 'reviewed-tool-schema-keyword.test.mjs'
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
    paths = {Path(__file__).resolve(), node, HERE / FIXTURE, HERE / CANDIDATE,
             HERE / 'list-patch-drift.py', HERE / 'port-map.txt', REPO / 'runtime/lib/rtbuild.py',
             REPO / 'runtime/patches/series', REPO / 'runtime/patches/pins.json'}
    paths.update((REPO / 'runtime/patches').glob('*.diff'))
    paths.update(chain.load_ports(HERE / 'port-map.txt', REPO).values())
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


def accepted(run, expected):
    return (not run.get('error') and run.get('exitCode') == 0
            and run.get('counts') == {'tests': 1, 'pass': 1, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 0}
            and run.get('moduleHookHits') == {'index': 1, 'checker': 1}
            and run.get('measurement') == {'entriesCalls': expected, 'diagnostic': DIAGNOSTIC})


def check_candidate(candidate, original):
    source, port = original.read_bytes(), candidate.read_bytes()
    expected = source.replace(OLD_CHECKER.encode(), CHECKER.encode())
    if source.count(OLD_CHECKER.encode()) != 2 or port != expected:
        raise ValueError('Candidate must preserve both original hunks byte-for-byte and only rename headers')


def script_for(prefix, overlay, expected):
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
            + 'process.env.REVIEWED_SCHEMA_ENTRIES=' + json.dumps(str(expected)) + ';\n'
            + 'await import(' + json.dumps((HERE / FIXTURE).as_uri()) + ');\n'
            + "process.on('exit',()=>{console.log('# REVIEWED_SCHEMA_HOOK '+JSON.stringify({moduleHookHits:hits,loadedOverlayUrls:[...loaded]}));"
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
                    evidence = re.findall(r'^(?:# )+REVIEWED_SCHEMA_' + marker + r' (.+)$', run.stdout, re.MULTILINE)
                    if len(evidence) != 1:
                        raise ValueError('Missing/duplicate schema ' + marker + ' evidence')
                    payload = json.loads(evidence[0])
                    if destination:
                        result[destination] = payload
                    else:
                        result.update(payload)
            except ValueError as error:
                result['error'] = str(error)
        return result
    except subprocess.TimeoutExpired:
        return {'argv': argv, 'exitCode': None, 'error': 'test timeout'}


def validate(prefix, node, work, timeout):
    chain = load(HERE / 'list-patch-drift.py')
    rt = chain.load_rtbuild(REPO)
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    candidate = (HERE / CANDIDATE).resolve(strict=True)
    check_candidate(candidate, REPO / 'runtime/patches' / ORIGINAL)
    if ORIGINAL in ports and ports[ORIGINAL] != candidate:
        raise ValueError('Registered candidate disagrees with reviewed manifest')
    ports[ORIGINAL] = candidate
    before = {}
    rows = chain.walk(rt, REPO, prefix, 'ohos', ports=ports, stop_before=ORIGINAL,
                      strict_ports=True, overlay_out=before)
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != CHECKER or len(parsed[0][1]) != 2:
        raise ValueError('Expected exactly the two original checker hunks')
    for rel in [INDEX, CHECKER]:
        if rel not in before:
            before[rel] = (prefix / rel).read_text(encoding='utf-8', errors='surrogateescape')
    if './shared-DGx6D7zk.js' not in before[INDEX] or 'assertSupportedJsonSchema' not in before[INDEX]:
        raise ValueError('Public index/checker export mapping changed')
    after = dict(before)
    after[CHECKER] = rt.apply_hunks(before[CHECKER], parsed[0][1], CANDIDATE)
    baseline = execute(node, script_for(prefix, before, 1), work, timeout)
    syntax = execute(node, after[CHECKER], work, timeout, syntax=True)
    fixed = execute(node, script_for(prefix, after, 0), work, timeout)
    return {'predecessors': rows, 'candidateSha256': sha(candidate), 'fixtureSha256': sha(HERE / FIXTURE),
            'instrumentation': 'none: public index and complete checker source loaded unchanged except candidate hunks',
            'overlaySha256': {r: hashlib.sha256(s.encode()).hexdigest() for r, s in after.items()},
            'baseline': baseline, 'syntax': syntax, 'fixed': fixed,
            'passed': accepted(baseline, 1) and syntax['exitCode'] == 0 and accepted(fixed, 0)}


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
    document = {'schema': 1, 'scope': 'Finite desktop public dsh-tools keyword table allocation and exact diagnostic; no full runtime/device/performance claim',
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
