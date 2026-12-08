#!/usr/bin/env python3
"""Finite PM01-03 real-method acceptance, not original live suites (6/5/4).

Read-only engine input. Each case freezes the strict shared predecessor overlay
once; baseline/fixed/negative execute real modules via Node registerHooks. Only
external work/report paths are written; fixture package operations are peers.
"""
import argparse
import importlib.util
import json
from pathlib import Path
from urllib.parse import unquote
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
TARGET = 'node_modules/@deepseek-ai/dsh-plugin-manager/lib/index.js'
FIXTURE = HERE / 'reviewed-pm-update.test.mjs'
CASES = {
    'pm01': ('zzzzzzzzzz-plugin-update-selection.diff', 'zzzzzzzzzz-plugin-update-selection-alpha2.diff',
             '720183aa78c940b95ed53717e7688eb062145c7446ecbe9c6de2305a196e3a61'),
    'pm02': ('zzzzzzzzzzzz-plugin-update-hmr-selection.diff', 'zzzzzzzzzzzz-plugin-update-hmr-selection-alpha2.diff',
             '3d104ce7f0aab986444cd1a21d66e3146f1dd67800f86165af7dedf5b873aaf5'),
    'pm03': ('zzzzzzzzzzzzz-plugin-update-hmr-precondition.diff', 'zzzzzzzzzzzzzz-plugin-update-hmr-precondition-alpha2.diff',
             'fde6add77e237e4bcbef940e8bbfb848365c75b567cc85f3ff08ca6ba23a3a52'),
}
MUTATIONS = {
    'pm01': ('result: await installTarget(true)', 'result: await installTarget(false)'),
    'pm02': ('enabled = selection.enabled;', ''),
    'pm03': ('const selection = { enabled, expectedFrom: from };', 'const selection = { enabled };'),
}
FAILURES = {
    # Without HMR, enabled=false only skips selectBundle(true); it does not
    # deselect a concurrently enabled manifest entry. Only stale true overrides
    # a completed disable. Keep enable-during-check as a passing control.
    'pm01': {'pm01 disable-during-check': (0, 1)},
    'pm02': {'pm02 disable-during-check': (0, 1), 'pm02 enable-during-check': (1, 0)},
    'pm03': {'pm03 newer-update': (0, 1)},
}


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def negative_source(source, case):
    old, new = MUTATIONS[case]
    if source.count(old) != 1:
        raise ValueError('Negative mutation must match exactly once: ' + case)
    return source.replace(old, new, 1)


def explicit_ports(chain):
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    for original, basename, _ in CASES.values():
        candidate = (HERE / basename).resolve(strict=True)
        if original in ports and ports[original].resolve() != candidate:
            raise ValueError('Port map disagrees with reviewed manifest: ' + original)
        ports[original] = candidate
    return ports


def stage(chain, rt, prefix, ports, case):
    original, basename, _ = CASES[case]
    candidate = HERE / basename
    overlay = {}
    predecessors = chain.walk(rt, REPO, prefix, 'ohos', ports=ports,
                              strict_ports=True, stop_before=original, overlay_out=overlay)
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != TARGET or not parsed[0][1]:
        raise ValueError('Candidate must contain one nonempty plugin-manager target')
    baseline = dict(overlay)
    if TARGET not in baseline:
        baseline[TARGET] = (prefix / TARGET).read_text(encoding='utf-8', errors='surrogateescape')
    fixed = dict(baseline)
    fixed[TARGET] = rt.apply_hunks(baseline[TARGET], parsed[0][1], basename)
    negative = dict(fixed)
    negative[TARGET] = negative_source(fixed[TARGET], case)
    return {'baseline': baseline, 'fixed': fixed, 'negative': negative}, predecessors


def accepted(run, case, arm):
    failures = {} if arm == 'fixed' else FAILURES[case]
    count = len(failures)
    return (not run.get('error') and run.get('exitCode') == (0 if arm == 'fixed' else 1)
            and run.get('moduleHookHits') == 1
            and run.get('counts') == {'tests': 4, 'pass': 4 - count, 'fail': count,
                                     'cancelled': 0, 'skipped': 0, 'todo': 0}
            and run.get('failures') == failures)


def script_for(common, prefix, overlay, case, temp):
    # Do not inspect or rewrite another generated script: predecessor sources can
    # themselves contain await import(...) text, including inside JSON strings.
    modules = {}
    for relative, source in overlay.items():
        if relative.endswith(('.js', '.mjs', '.cjs')):
            modules[unquote((prefix / relative).as_uri()).casefold()] = {
                'source': source, 'format': 'commonjs' if relative.endswith('.cjs') else 'module',
            }
    wanted = unquote((prefix / TARGET).as_uri()).casefold()
    return ("import { registerHooks } from 'node:module';\n"
            + 'const modules=' + json.dumps(modules, ensure_ascii=True) + ';\n'
            + 'const wanted=' + json.dumps(wanted) + '; let hits=0; const loaded=new Set();\n'
            + "registerHooks({load(url,context,next){const key=decodeURIComponent(url).toLowerCase();"
              "if(Object.hasOwn(modules,key)){loaded.add(key);if(key===wanted)hits++;"
              "return {...modules[key],shortCircuit:true};}return next(url,context);}});\n"
            # Keep the existing execution helper's structured evidence protocol.
            + "process.on('exit',()=>{console.log('# REVIEWED_TERMINAL_HOOK '+JSON.stringify({moduleHookHits:hits,loadedOverlayUrls:[...loaded]}));"
              "if(hits!==1)process.exitCode=1;});\n"
            + 'process.env.REVIEWED_PM_CASE=' + json.dumps(case) + ';\n'
            + 'process.env.REVIEWED_PM_WORK=' + json.dumps(str(temp)) + ';\n'
            + 'await import(' + json.dumps(FIXTURE.as_uri()) + ');\n')


def validate(common, prefix, node, work, timeout, selected=None):
    chain = load(HERE / 'list-patch-drift.py', 'reviewed_pm_chain')
    rt = chain.load_rtbuild(REPO)
    ports = explicit_ports(chain)
    results = {}
    for case in selected or tuple(CASES):
        original, basename, expected_sha = CASES[case]
        candidate = HERE / basename
        if common.sha(candidate.read_bytes()) != expected_sha:
            raise ValueError('Frozen candidate hash changed: ' + basename)
        arms, predecessors = stage(chain, rt, prefix, ports, case)
        runs = {}
        for arm, overlay in arms.items():
            label = case + '-' + arm
            temp = (work / label).resolve()
            script = script_for(common, prefix, overlay, case, temp)
            run = common.execute(node, script, prefix, work, label, timeout)
            run['overlaySha256'] = {r: common.sha(s.encode('utf-8', errors='surrogateescape'))
                                    for r, s in sorted(overlay.items())}
            run['passed'] = accepted(run, case, arm)
            runs[arm] = run
        results[case] = {'original': original, 'candidate': basename,
                         'candidateSha256': expected_sha, 'predecessors': predecessors,
                         'arms': runs, 'passed': all(r['passed'] for r in runs.values())}
    return {'cases': results, 'fixtureSha256': common.sha(FIXTURE.read_bytes()),
            'runnerSha256': common.sha(Path(__file__).read_bytes()),
            'loaderHelperSha256': common.sha((HERE / 'validate-reviewed-terminal.py').read_bytes()),
            'sharedWalkerSha256': common.sha((HERE / 'list-patch-drift.py').read_bytes()),
            'portMapSha256': common.sha((HERE / 'port-map.txt').read_bytes()),
            'passed': all(r['passed'] for r in results.values())}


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
    parser.add_argument('--case', choices=['all', *CASES], default='all')
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve(strict=True)
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0 or report.is_relative_to(prefix) or work.is_relative_to(prefix):
        parser.error('Positive timeout and report/work-dir outside prefix required')
    common = load(HERE / 'validate-reviewed-terminal.py', 'reviewed_pm_loader')
    document = {'schema': 1, 'scope': 'Finite real Context/PluginManager update/install/remove methods with controlled registry, inventory, package and reload peers; not original live 6/5/4 suites, HMR watcher, lock, OH or package-manager integration proof',
                'prefix': str(prefix), 'node': str(node), 'passed': False}
    before_hash, before = common.fingerprint(prefix)
    document['prefixBeforeSha256'] = before_hash
    try:
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires 0.2.3-alpha.2 prefix')
        document['dshVersion'] = version
        work.mkdir(parents=True, exist_ok=True)
        document['selectedCases'] = list(CASES) if args.case == 'all' else [args.case]
        document['validation'] = validate(common, prefix, node, work, args.timeout, document['selectedCases'])
    except (Exception, SystemExit) as error:
        document['error'] = str(error)
    finally:
        after_hash, after = common.fingerprint(prefix)
        document['prefixAfterSha256'] = after_hash
        document['prefixUnchanged'] = before == after
        document['changedPaths'] = [r for r in sorted(before.keys() | after.keys()) if before.get(r) != after.get(r)]
    document['passed'] = (not document.get('error') and document['prefixUnchanged']
                          and document.get('validation', {}).get('passed', False))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(document, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': document['passed'], 'prefixUnchanged': document['prefixUnchanged'], 'report': str(report)}))
    return 0 if document['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
