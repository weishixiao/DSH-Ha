#!/usr/bin/env python3
"""Two reviewed LLM ports, per-original strict snapshots and in-memory hooks.

Only work-dir and report are written. Attachment's unchanged three-test fixture
uses real missing-object filesystem I/O inside its private TEMP. No prefix copy,
engine writes, root port-map default, provider traffic or usage/empty-name ports.
Text proof is a direct real-function test, not a public prepared-call proof.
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
    'attachment': {
        'original': 'deepseek-attachment-error.diff',
        'target': 'node_modules/@deepseek-ai/dsh-llm-deepseek/lib/index.js',
        'hunks': 2, 'tests': 3,
        'test': REPO / 'runtime/tests/deepseek-attachment-error.test.mjs',
        'red': 'missing image object keeps its attachment diagnosis before auth or fetch',
    },
    'text': {
        'original': 'ohos-piai-text-preabort.diff',
        'target': 'node_modules/@deepseek-ai/dsh-llm-pi-ai/lib/index.js',
        'hunks': 1, 'tests': 2,
        'test': HERE / 'reviewed-llm-text-preabort.test.mjs',
        'red': 'text preabort preserves the reason before touching messages',
    },
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def absolute(value):
    path = Path(value)
    if not path.is_absolute():
        raise argparse.ArgumentTypeError('Absolute path required')
    return path


def isolated(prefix, work, report):
    # Both directions matter: a work ancestor could contain the immutable prefix.
    for path in (work, report):
        if path.is_relative_to(prefix) or prefix.is_relative_to(path):
            raise ValueError('Work/report must be disjoint from prefix')
    if work.is_relative_to(REPO) or report.is_relative_to(REPO):
        raise ValueError('Work/report must be outside the checkout')


def counts(output):
    result = {}
    for key in ('tests', 'pass', 'fail', 'skipped', 'cancelled', 'todo'):
        matches = re.findall(r'^# ' + key + r' (\d+)\s*$', output, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError('Missing or duplicate TAP count: ' + key)
        result[key] = int(matches[0])
    return result


def accepted(run, case, fixed):
    expected = dict(tests=case['tests'], **{'pass': case['tests'] if fixed else case['tests'] - 1},
                    fail=0 if fixed else 1, skipped=0, cancelled=0, todo=0)
    if run.get('error') or run.get('counts') != expected or run.get('exitCode') != (0 if fixed else 1):
        return False
    if run.get('targetHookHits') != 1:
        return False
    output = run.get('stdout', '')
    failures = re.findall(r'^not ok \d+ - ([^\n]+)', output, re.MULTILINE)
    if fixed:
        return failures == []
    if failures != [case['red']]:
        return False
    block = re.search(r'^not ok \d+ - ' + re.escape(case['red'])
                      + r'\n(.*?)(?=^  \.\.\.)', output, re.MULTILINE | re.DOTALL)
    return (block is not None and "code: 'ERR_ASSERTION'" in block[1]
            and "name: 'AssertionError'" in block[1])


def stage(chain, rt, prefix, ports, case, candidate):
    overlay = {}
    rows = chain.walk(rt, REPO, prefix, 'ohos', ports=ports,
                      stop_before=case['original'], strict_ports=True, overlay_out=overlay)
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != case['target'] or len(parsed[0][1]) != case['hunks']:
        raise ValueError('Candidate target/hunk count differs from reviewed small port')
    if any(not before or not after for before, after in parsed[0][1]):
        raise ValueError('Empty candidate hunk')
    raw = overlay.get(case['target'])
    if raw is None:
        raw = (prefix / case['target']).read_text(encoding='utf-8', errors='surrogateescape')
    baseline = {**overlay, case['target']: raw}
    fixed = {**baseline, case['target']: rt.apply_hunks(raw, parsed[0][1], candidate.name)}
    return {'baseline': baseline, 'fixed': fixed}, rows


def script_for(prefix, overlay, case):
    modules = {}
    for rel, source in overlay.items():
        path = Path(rel)
        if path.is_absolute() or '..' in path.parts or not (prefix / path).resolve().is_relative_to(prefix):
            raise ValueError('Overlay path escapes prefix')
        if rel.endswith(('.js', '.mjs', '.cjs')):
            key = unquote((prefix / rel).as_uri()).casefold()
            modules[key] = {'source': source, 'format': 'commonjs' if rel.endswith('.cjs') else 'module'}
    wanted = unquote((prefix / case['target']).as_uri()).casefold()
    if case['original'] == CASES['text']['original']:
        modules[wanted]['source'] += '\nexport { textOnlyContext };\n'
    script = ("import { registerHooks } from 'node:module';\nconst modules=" + json.dumps(modules)
              + ';const wanted=' + json.dumps(wanted) + ';let hits=0;const loaded=new Set();\n'
              + "registerHooks({load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();"
                "if(Object.hasOwn(modules,key)){loaded.add(key);if(key===wanted)hits++;"
                "return {...modules[key],shortCircuit:true};}return next(url,ctx);}});\n"
              + "process.on('exit',()=>{console.log('# REVIEWED_LLM_SMALL_HOOK '+JSON.stringify({targetHookHits:hits,loadedOverlayUrls:[...loaded]}));if(hits!==1)process.exitCode=1;});\n")
    if case['original'] == CASES['text']['original']:
        script += 'globalThis.__reviewedLlmSmall=await import(' + json.dumps((prefix / case['target']).as_uri()) + ');\n'
    script += 'await import(' + json.dumps(case['test'].as_uri()) + ');\n'
    return script


def execute(common, node, script, prefix, work, timeout):
    work.mkdir(parents=True, exist_ok=False)
    argv = [str(node), '--test-reporter=tap', '--input-type=module', '-']
    env = common.clean_environment(prefix, work)
    # Original attachment fixture prioritizes DSH_TEST_PREFIX; never inherit it.
    env['DSH_TEST_PREFIX'] = str(prefix)
    try:
        proc = subprocess.run(argv, input=script, capture_output=True, text=True,
                              encoding='utf-8', errors='replace', cwd=work, env=env, timeout=timeout)
        run = {'argv': argv, 'cwd': str(work), 'environment': env, 'exitCode': proc.returncode,
               'stdout': proc.stdout, 'stderr': proc.stderr}
        try:
            run['counts'] = counts(proc.stdout)
            evidence = re.findall(r'^# REVIEWED_LLM_SMALL_HOOK (.+)$', proc.stdout, re.MULTILINE)
            if len(evidence) != 1:
                raise ValueError('Missing or duplicate hook evidence')
            run.update(json.loads(evidence[0]))
        except (ValueError, json.JSONDecodeError) as error:
            run['error'] = str(error)
        return run
    except subprocess.TimeoutExpired:
        return {'argv': argv, 'error': 'test timeout', 'exitCode': None}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'work-dir', 'report', 'text-candidate', 'attachment-candidate'):
        parser.add_argument('--' + name, type=absolute, required=True)
    parser.add_argument('--predecessor-map', type=absolute,
                        help='Optional explicit predecessor substitutions; no default/root map is loaded')
    parser.add_argument('--timeout', type=float, default=90)
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve(strict=True)
    work, report = args.work_dir.resolve(), args.report.resolve()
    isolated(prefix, work, report)
    if args.timeout <= 0:
        parser.error('Positive timeout required')
    common = load(HERE / 'validate-reviewed-terminal-clock.py', 'reviewed_llm_small_common')
    chain = load(HERE / 'list-patch-drift.py', 'reviewed_llm_small_chain')
    candidates = {name: getattr(args, name + '_candidate').resolve(strict=True) for name in CASES}
    for path in candidates.values():
        if path.is_relative_to(work) or path == report:
            parser.error('Candidates must be outside mutable outputs')
    ports = chain.load_ports(args.predecessor_map.resolve(strict=True), REPO) if args.predecessor_map else {}
    # Explicit small candidates are also predecessors of the later text port.
    for name, case in CASES.items():
        if case['original'] in ports and ports[case['original']] != candidates[name]:
            parser.error('Explicit candidate disagrees with predecessor map')
        ports[case['original']] = candidates[name]
    doc = {'schema': 1, 'passed': False, 'prefix': str(prefix), 'node': str(node),
           'scope': 'Direct textOnlyContext 2 cases; unchanged real attachment adapter/store 3 cases; no public text prepared-call, full host or usage/empty-name proof',
           'inputs': {'runnerSha256': digest(Path(__file__).read_bytes()),
                      'walkerSha256': digest((HERE / 'list-patch-drift.py').read_bytes()),
                      'commonSha256': digest((HERE / 'validate-reviewed-terminal-clock.py').read_bytes()),
                      'rtbuildSha256': digest((REPO / 'runtime/lib/rtbuild.py').read_bytes()),
                      'seriesSha256': digest((REPO / 'runtime/patches/series').read_bytes()),
                      'pinsSha256': digest((REPO / 'runtime/patches/pins.json').read_bytes()),
                      'predecessorMapSha256': digest(args.predecessor_map.read_bytes()) if args.predecessor_map else None,
                      'substitutions': {name: {'path': str(path), 'sha256': digest(path.read_bytes())}
                                        for name, path in sorted(ports.items())}}}
    before_hash, before = common.fingerprint(prefix)
    doc['prefixBeforeSha256'] = before_hash
    try:
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires alpha.2 prefix')
        attachment_test = CASES['attachment']['test'].read_bytes()
        if digest(attachment_test.replace(b'\r\n', b'\n')) != '629fd89ca1c3934d84955e1b35371a5f44694ee9d1af02f614edac449475f209':
            raise ValueError('Original three-test attachment fixture changed')
        work.mkdir(parents=True, exist_ok=False)
        doc['nodeVersion'] = subprocess.check_output([str(node), '--version'], text=True).strip()
        doc['cases'] = {}
        rt = chain.load_rtbuild(REPO)
        for name, case in CASES.items():
            arms, rows = stage(chain, rt, prefix, ports, case, candidates[name])
            entry = {'candidate': str(candidates[name]), 'candidateSha256': digest(candidates[name].read_bytes()),
                     'test': str(case['test']), 'testSha256': digest(case['test'].read_bytes()),
                     'originalSha256': digest((REPO / 'runtime/patches' / case['original']).read_bytes()),
                     'predecessors': rows, 'arms': {}}
            for label, overlay in arms.items():
                run = execute(common, node, script_for(prefix, overlay, case), prefix,
                              work / (name + '-' + label), args.timeout)
                run['overlaySha256'] = {p: digest(s.encode('utf-8', errors='surrogateescape')) for p, s in sorted(overlay.items())}
                run['passed'] = accepted(run, case, label == 'fixed')
                entry['arms'][label] = run
            entry['passed'] = all(r['passed'] for r in entry['arms'].values())
            doc['cases'][name] = entry
    except (Exception, SystemExit) as error:
        doc['error'] = str(error)
    finally:
        after_hash, after = common.fingerprint(prefix)
        doc['prefixAfterSha256'] = after_hash
        doc['prefixUnchanged'] = before == after
        doc['changedPaths'] = [p for p in sorted(before.keys() | after.keys()) if before.get(p) != after.get(p)]
    doc['passed'] = not doc.get('error') and doc['prefixUnchanged'] and len(doc.get('cases', {})) == 2 and all(c['passed'] for c in doc['cases'].values())
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': doc['passed'], 'report': str(report)}))
    return 0 if doc['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
