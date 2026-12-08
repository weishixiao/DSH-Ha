#!/usr/bin/env python3
"""Finite real pi-ai empty collection acceptance; strict memory overlay, no prefix writes.
Four absolute paths required. Work/report must be outside the runtime prefix.
Original seven public registration/model/HTTP cases: baseline and exact inverse 3/7, fixed 7/7.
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
ORIGINAL = 'ohos-piai-empty-models.diff'
CANDIDATE = 'ohos-piai-empty-models-alpha2.diff'
FIXTURE = REPO / 'runtime/tests/ohos/piai-empty-models.test.mjs'
NETWORK = REPO / 'runtime/tests/ohos/piai-empty-models-network.mjs'
TARGET = 'node_modules/@deepseek-ai/dsh-llm-pi-ai/lib/index.js'


def load(path, name='reviewed_empty_chain'):
    spec = importlib.util.spec_from_file_location(name, path)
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
    paths = {Path(__file__).resolve(), node, FIXTURE, NETWORK, HERE / CANDIDATE,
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


FAILED_NAMES = [
 'real builtin route registration retains only the configured provider state',
 'real private route registration retains no unrelated builtin state',
 'empty plugin retains the full directory and registers no adapter; explicit empty adapter remains empty',
 'unchanged profiles reuse a snapshot; volatile route replacement keeps the old snapshot intact',
]


def accepted(run, fixed=False):
    fails=0 if fixed else 4
    return (not run.get('error') and run.get('exitCode') == (0 if fixed else 1)
            and run.get('moduleHookHits') == 1
            and run.get('counts') == {'tests':7,'pass':7-fails,'fail':fails,'cancelled':0,'skipped':0,'todo':0}
            and run.get('failedTests') == ([] if fixed else FAILED_NAMES))


def inverse_hunks(source,hunks):
    result=source
    for old,new in reversed(hunks):
        if result.count(new)!=1:raise ValueError('Inverse hunk must match exactly once')
        result=result.replace(new,old,1)
    return result


def script_for(prefix, overlay, work):
    modules = {unquote((prefix / rel).as_uri()).casefold(): {
        'format': 'commonjs' if rel.endswith('.cjs') else 'module', 'source': text}
        for rel, text in overlay.items() if rel.endswith(('.js', '.mjs', '.cjs'))}
    target = unquote((prefix / TARGET).as_uri()).casefold()
    return ("import {registerHooks} from 'node:module';\nconst modules=" + json.dumps(modules) + ';\n'
            + 'const target=' + json.dumps(target) + ';let hits=0;const loaded=new Set();\n'
            + "registerHooks({load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();"
              "if(Object.hasOwn(modules,key)){loaded.add(key);if(key===target)hits++;return {...modules[key],shortCircuit:true};}return next(url,ctx);}});\n"
            + 'process.env.DSH_PREFIX=' + json.dumps(str(prefix)) + ';\n'
            + 'for(const key of ["TEMP","TMP","TMPDIR"])process.env[key]=' + json.dumps(str(work)) + ';\n'
            + 'await import(' + json.dumps(NETWORK.as_uri()) + ');\n'
            + 'await import(' + json.dumps(FIXTURE.as_uri()) + ');\n'
            + "process.on('exit',()=>{console.log('# REVIEWED_EMPTY_HOOK '+JSON.stringify({moduleHookHits:hits,loadedOverlayUrls:[...loaded]}));"
              "if(hits!==1)process.exitCode=1;});\n")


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
                evidence = re.findall(r'^# REVIEWED_EMPTY_HOOK (.+)$', run.stdout, re.MULTILINE)
                if len(evidence) != 1:
                    raise ValueError('Missing/duplicate module hook evidence')
                result.update(json.loads(evidence[0]))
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
    candidate = (HERE / CANDIDATE).resolve(strict=True)
    if ORIGINAL in ports and ports[ORIGINAL] != candidate:
        raise ValueError('Registered candidate disagrees with reviewed manifest')
    ports[ORIGINAL] = candidate
    before = {}
    rows = chain.walk(rt, REPO, prefix, 'ohos', ports=ports, stop_before=ORIGINAL,
                      strict_ports=True, overlay_out=before)
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != TARGET or len(parsed[0][1]) != 2:
        raise ValueError('Unexpected candidate targets/hunks')
    before.setdefault(TARGET, (prefix / TARGET).read_text(encoding='utf-8', errors='surrogateescape'))
    after = dict(before)
    after[TARGET] = rt.apply_hunks(before[TARGET], parsed[0][1], CANDIDATE)
    baseline = execute(node, script_for(prefix, before, work), work, timeout)
    syntax = execute(node, after[TARGET], work, timeout, syntax=True)
    fixed = execute(node, script_for(prefix, after, work), work, timeout)
    negative=dict(after);negative[TARGET]=inverse_hunks(after[TARGET],parsed[0][1])
    if negative[TARGET] != before[TARGET]:raise ValueError('Negative must equal same-stage target baseline')
    reverted=execute(node,script_for(prefix,negative,work),work,timeout)
    return {'predecessors': rows, 'candidateSha256': sha(candidate), 'fixtureSha256': sha(FIXTURE),
            'overlaySha256': {r: hashlib.sha256(s.encode()).hexdigest() for r, s in after.items()},
            'baseline': baseline, 'negative': reverted, 'negativeEdit': {'inverseHunks':2,'matchesPerHunk':1,'equalsBaseline':True},
            'syntax': syntax, 'fixed': fixed,
            'passed': accepted(baseline) and syntax['exitCode'] == 0 and accepted(fixed,True) and accepted(reverted)}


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
    document = {'schema': 1, 'scope': 'Finite desktop actual Cordis/LlmRuntime/pi-ai public registration, model snapshots and synthetic loopback HTTP; no real credentials/device/performance magnitude proof',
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
