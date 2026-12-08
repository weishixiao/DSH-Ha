#!/usr/bin/env python3
"""DashScope finite public SDK acceptance: original five + 18 payload cases.

No retirement, map edits, source extraction or engine writes. All three arms
share one per-original strict snapshot. Negative removes only the DashScope
guard, preserving alpha.2 default custom-host semantics and all prior patches.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
ORIGINAL = 'piai-dashscope-system-role.diff'
REL = 'node_modules/@earendil-works/pi-ai/dist/api/openai-completions.js'
ORIGINAL_TEST = REPO / 'runtime/tests/piai-dashscope-system-role.test.mjs'
MATRIX = HERE / 'reviewed-dashscope-role.test.mjs'
CROSS = {'DashScope payload matrix: cross ' + name for name in (
    'exact HTTPS default port', 'trailing slash', 'intl host', 'hongkong host',
    'qianwen maas', 'cn-beijing qianwen', 'anchored workspace')}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def sha(raw): return hashlib.sha256(raw).hexdigest()


def failed_cases(output):
    rows = {}
    for match in re.finditer(r'^not ok \d+ - ([^\n]+)\n(.*?)(?=^  \.\.\.)', output, re.MULTILINE | re.DOTALL):
        name, block = match.groups()
        if name in rows: raise ValueError('Duplicate failed case')
        rows[name] = block
    return rows


def accepted(run, suite, arm):
    tests = 5 if suite == 'original' else 18
    red = suite == 'matrix' and arm != 'fixed'
    if run.get('error') or run.get('hookHits') != 1 or run.get('exitCode') != (1 if red else 0): return False
    if run.get('counts') != {'tests': tests, 'pass': tests - (7 if red else 0), 'fail': 7 if red else 0,
                             'skipped': 0, 'cancelled': 0, 'todo': 0}: return False
    records = run.get('failures', {})
    if set(records) != (CROSS if red else set()): return False
    if any(s in run.get('stdout', '') + run.get('stderr', '') for s in ('unhandledRejection', 'uncaughtException', 'LOADER_HOOK_MISS')): return False
    return all("code: 'ERR_ASSERTION'" in block and "name: 'AssertionError'" in block
               and 'instruction role boundary' in block and "actual: 'developer'" in block
               and "expected: 'system'" in block for block in records.values())


def inverse_guard(source):
    token = 'supportsDeveloperRole: !isDashScopeOpenAI && isOpenAI,'
    if source.count(token) != 1: raise ValueError('Unique reviewed DashScope guard required')
    return source.replace(token, 'supportsDeveloperRole: isOpenAI,', 1)


def stage(chain, rt, prefix, ports, candidate):
    overlay = {}
    rows = chain.walk(rt, REPO, prefix, 'ohos', ports=ports, strict_ports=True,
                      stop_before=ORIGINAL, overlay_out=overlay)
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != REL or len(parsed[0][1]) != 1: raise ValueError('Expected one SDK target and one reviewed hunk')
    raw = overlay.get(REL)
    if raw is None: raw = (prefix / REL).read_text(encoding='utf-8')
    fixed = rt.apply_hunks(raw, parsed[0][1], candidate.name)
    baseline = {**overlay, REL: raw}
    return {'baseline': baseline, 'fixed': {**baseline, REL: fixed}, 'negative': {**baseline, REL: inverse_guard(fixed)}}, rows


def script_for(prefix, overlay, test):
    modules = {}
    for relative, source in overlay.items():
        p = Path(relative)
        if p.is_absolute() or '..' in p.parts or not (prefix / p).resolve().is_relative_to(prefix): raise ValueError('Overlay escapes prefix')
        if relative.endswith(('.js', '.mjs', '.cjs')):
            modules[unquote((prefix / relative).as_uri()).casefold()] = {'source': source, 'format': 'commonjs' if relative.endswith('.cjs') else 'module'}
    target = unquote((prefix / REL).as_uri()).casefold()
    return ("import{registerHooks}from'node:module';const modules=" + json.dumps(modules)
            + ';const target=' + json.dumps(target) + ';let hits=0;const loaded=new Set();\n'
            + "registerHooks({load(url,c,next){const key=decodeURIComponent(url).toLowerCase();if(Object.hasOwn(modules,key)){loaded.add(key);if(key===target)hits++;return{...modules[key],shortCircuit:true};}return next(url,c);}});\n"
            + "process.on('exit',()=>{console.log('# DASHSCOPE_HOOK '+JSON.stringify({hookHits:hits,loadedOverlayUrls:[...loaded]}));if(hits!==1){console.error('LOADER_HOOK_MISS');process.exitCode=1;}});\n"
            + 'await import(' + json.dumps(test.as_uri()) + ');\n')


def execute(common, node, prefix, work, overlay, test, timeout):
    work.mkdir(parents=True, exist_ok=False)
    env = common.clean_environment(prefix, work); env['DSH_TEST_PREFIX'] = str(prefix)
    argv = [str(node), '--test-reporter=tap', '--input-type=module', '-']
    try:
        p = subprocess.run(argv, input=script_for(prefix, overlay, test), capture_output=True,
                           encoding='utf-8', errors='replace', env=env, cwd=work, timeout=timeout)
        run = {'argv': argv, 'cwd': str(work), 'environment': env, 'exitCode': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr}
        try:
            run['counts'] = common.tap_counts(p.stdout); run['failures'] = failed_cases(p.stdout)
            hooks = re.findall(r'^# DASHSCOPE_HOOK (.+)$', p.stdout, re.MULTILINE)
            if len(hooks) != 1: raise ValueError('Missing or duplicate hook evidence')
            run.update(json.loads(hooks[0]))
        except (ValueError, json.JSONDecodeError) as error: run['error'] = str(error)
        return run
    except subprocess.TimeoutExpired: return {'error': 'timeout is not feature evidence', 'exitCode': None}


def main(argv=None):
    common = load('dashscope_common', HERE / 'validate-reviewed-terminal-clock.py')
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'candidate', 'work-dir', 'report'): parser.add_argument('--' + name, type=common.absolute, required=True)
    parser.add_argument('--predecessor-map', type=common.absolute, default=HERE / 'port-map.txt',
                        help='Explicit map override; default is the current main predecessor map')
    parser.add_argument('--timeout', type=float, default=60)
    a = parser.parse_args(argv)
    prefix, node, candidate = (p.resolve(strict=True) for p in (a.prefix, a.node, a.candidate))
    work, report = a.work_dir.resolve(), a.report.resolve()
    for output in (work, report):
        if output.is_relative_to(prefix) or prefix.is_relative_to(output) or output.is_relative_to(REPO): parser.error('External disjoint outputs required')
    if work.exists() or candidate.is_relative_to(work) or candidate == report or a.timeout <= 0: parser.error('Fresh work and immutable candidate required')
    chain = load('dashscope_chain', HERE / 'list-patch-drift.py')
    predecessor_map = a.predecessor_map.resolve(strict=True)
    ports = chain.load_ports(predecessor_map, REPO)
    if ORIGINAL in ports and ports[ORIGINAL].resolve() != candidate: parser.error('Candidate disagrees with map')
    ports[ORIGINAL] = candidate
    inputs = {'candidate': candidate, 'matrix': MATRIX, 'originalTest': ORIGINAL_TEST,
              'runner': Path(__file__), 'common': HERE / 'validate-reviewed-terminal-clock.py',
              'walker': HERE / 'list-patch-drift.py', 'rtbuild': REPO / 'runtime/lib/rtbuild.py',
              'series': REPO / 'runtime/patches/series', 'pins': REPO / 'runtime/patches/pins.json', 'node': node}
    inputs['map'] = predecessor_map
    inputs.update({'patch:' + p.name: p for p in (REPO / 'runtime/patches').glob('*.diff')})
    inputs.update({'port:' + name: path for name, path in ports.items()})
    before_inputs = {n: {'path': str(p), 'sha256': sha(p.read_bytes())} for n, p in inputs.items()}
    before_hash, before = common.fingerprint(prefix)
    doc = {'schema': 1, 'passed': False, 'scope': 'Original five plus 18 actual SDK payload cases; no provider acceptance, retirement or full chain proof', 'inputsBefore': before_inputs, 'prefixBeforeSha256': before_hash}
    try:
        version = subprocess.check_output([str(node), '--version'], text=True).strip()
        if version != 'v24.22.3': raise ValueError('Exact official Node24.22.3 required')
        doc['actualNodeVersion'] = version
        if json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version'] != '0.2.3-alpha.2': raise ValueError('Requires alpha.2')
        work.mkdir(parents=True, exist_ok=False)
        arms, rows = stage(chain, chain.load_rtbuild(REPO), prefix, ports, candidate)
        doc['predecessors'] = rows; doc['arms'] = {}
        for arm, overlay in arms.items():
            doc['arms'][arm] = {}
            for suite, test in [('original', ORIGINAL_TEST), ('matrix', MATRIX)]:
                run = execute(common, node, prefix, work / (arm + '-' + suite), overlay, test, a.timeout)
                run['overlaySha256'] = {r: sha(s.encode('utf-8', errors='surrogateescape')) for r, s in sorted(overlay.items())}
                run['passed'] = accepted(run, suite, arm); doc['arms'][arm][suite] = run
    except (Exception, SystemExit) as error: doc['error'] = str(error)
    finally:
        after_hash, after = common.fingerprint(prefix); after_inputs = {n: {'path': str(p), 'sha256': sha(p.read_bytes())} for n, p in inputs.items()}
        doc.update(prefixAfterSha256=after_hash, prefixUnchanged=before == after,
                   changedPaths=[p for p in sorted(before.keys() | after.keys()) if before.get(p) != after.get(p)],
                   inputsAfter=after_inputs, inputsUnchanged=before_inputs == after_inputs)
    doc['passed'] = (not doc.get('error') and doc['prefixUnchanged'] and doc['inputsUnchanged']
                     and len(doc.get('arms', {})) == 3 and all(r['passed'] for suites in doc['arms'].values() for r in suites.values()))
    report.parent.mkdir(parents=True, exist_ok=True); report.write_text(json.dumps(doc, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'passed': doc['passed'], 'report': str(report)})); return 0 if doc['passed'] else 1


if __name__ == '__main__': raise SystemExit(main())
