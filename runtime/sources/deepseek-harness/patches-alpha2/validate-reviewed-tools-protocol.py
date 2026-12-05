#!/usr/bin/env python3
"""Finite real caller/bridge acceptance; no phone/device or lifecycle retry claim.

Full strict predecessor overlays load only in memory; engine prefix is read-only.
Caller uses real Agents/native/PTC and the existing synthetic stdio peer. Signals
uses the real bridge and native pipeline with a controlled result producer.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
PHONE = 'zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-phone-caller.diff'
SIGNALS = 'zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-companion-signals.diff'
CASES = {
    'caller': {'original': PHONE, 'candidate': 'phone-caller-alpha2.diff',
               'sha256': '14b8f05765a7bc4ede96e2918c0345b2c6680bc8a32ed895a2c20cb38872a79f',
               'fixture': 'reviewed-phone-caller.test.mjs', 'tests': 4,
               'target': 'node_modules/@deepseek-ai/dsh-mcp-client/lib/index.js'},
    'signals': {'original': SIGNALS, 'candidate': 'companion-signals-reviewed-after-recall-alpha2.diff',
                'sha256': '0bf1e7301bb65b9f4894ce9f4d7fb203fb367f4a4d939cdcfedf91030feb604d',
                'fixture': 'reviewed-companion-signals.test.mjs', 'tests': 2,
                'target': 'node_modules/@deepseek-ai/dsh-tools/lib/index.js'},
}
CALLER_FAILURES = {
    'shared MCP client keeps two Agents and each turn separate, arguments cannot replace caller',
    'a delayed call keeps its admitted turn while a later turn completes',
    'PTC inherits the outer caller through the real nested binding, with its own cancellation signal',
}
SIGNALS_VERSION = 'bridge capability requires tools and pipeline protocol versions, then real producer provenance'
SIGNALS_FACT = 'real native pipeline emits metadata-only post-commit execution facts and strips forged provenance'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def mutate(overlay, case):
    result = dict(overlay)
    target = CASES[case]['target']
    old, new = (('opts.dshGoPhoneCaller && execution.phoneCaller !== void 0',
                 'false && execution.phoneCaller !== void 0') if case == 'caller' else
                ('export const dshGoCompanionResultVersion = 1;', ''))
    if result[target].count(old) != 1:
        raise ValueError('Negative mutation must match exactly once: ' + case)
    result[target] = result[target].replace(old, new, 1)
    return result


def stage(chain, rt, prefix, ports, case):
    config = CASES[case]
    baseline = {}
    rows = chain.walk(rt, REPO, prefix, 'ohos', ports=ports, strict_ports=True,
                      stop_before=config['original'], overlay_out=baseline)
    parsed = rt.parse_unified_diff((HERE / config['candidate']).read_text(encoding='utf-8'))
    targets = [r for r, _ in parsed]
    expected = ({'node_modules/@deepseek-ai/' + r for r in (
        'dsh-mcp-client/lib/index.js', 'dsh-tool-executor-ptc/lib/_chunks/ptc-calls-B2yhcs6M.js',
        'dsh-tools/lib/types/contracts.d.ts', 'dsh-mcp-client/lib/types/index.d.ts',
        'dsh-mcp-client/lib/types/config.d.ts', 'dsh-mcp-client/lib/types/tools.d.ts')}
        if case == 'caller' else {'node_modules/@deepseek-ai/' + r for r in (
            'dsh-tool-bash/lib/index.js', 'dsh-tools/lib/index.js', 'dsh-tools/lib/pipeline.js')})
    if len(targets) != len(set(targets)) or set(targets) != expected or any(not h for _, h in parsed):
        raise ValueError('Unexpected/empty/repeated candidate targets: ' + case)
    fixed = dict(baseline)
    for relative, hunks in parsed:
        if relative not in baseline:
            baseline[relative] = (prefix / relative).read_text(encoding='utf-8', errors='surrogateescape')
        fixed[relative] = rt.apply_hunks(baseline[relative], hunks, config['candidate'])
    return {'baseline': baseline, 'fixed': fixed, 'negative': mutate(fixed, case)}, rows


def script_for(prefix, overlay, case):
    modules = {unquote((prefix / r).as_uri()).casefold(): {
        'source': s, 'format': 'commonjs' if r.endswith('.cjs') else 'module'}
        for r, s in overlay.items() if r.endswith(('.js', '.mjs', '.cjs'))}
    target = unquote((prefix / CASES[case]['target']).as_uri()).casefold()
    return ("import { registerHooks } from 'node:module';\n"
            + 'const modules=' + json.dumps(modules, ensure_ascii=True) + ';\n'
            + 'const wanted=' + json.dumps(target) + '; let hits=0; const loaded=new Set();\n'
            + "registerHooks({load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();"
              "if(Object.hasOwn(modules,key)){loaded.add(key);if(key===wanted)hits++;"
              "return {...modules[key],shortCircuit:true};}return next(url,ctx);}});\n"
            + "process.on('exit',()=>{console.log('# REVIEWED_TERMINAL_HOOK '+JSON.stringify({moduleHookHits:hits,loadedOverlayUrls:[...loaded]}));"
              "if(hits!==1)process.exitCode=1;});\n"
            + 'process.env.REVIEWED_PROTOCOL_REPO=' + json.dumps(str(REPO)) + ';\n'
            + 'process.env.REVIEWED_PHONE_PEER=' + json.dumps((REPO/'runtime/tests/fixtures/phone-caller-mcp.mjs').resolve(strict=True).as_uri()) + ';\n'
            + 'await import(' + json.dumps((HERE / CASES[case]['fixture']).as_uri()) + ');\n')


def failures(output):
    result = {}
    for match in re.finditer(r'^not ok \d+ - ([^\n]+)\n(.*?)(?=^# Subtest:|^1\.\.\d+|\Z)', output, re.M | re.S):
        name, block = match.groups()
        code = re.findall(r"^\s+code: '([^']+)'", block, re.M)
        if name in result or len(code) != 1:
            raise ValueError('Missing/duplicate failure diagnostic: ' + name)
        # Caller missing metadata yields TypeError on null caller; signals absent
        # registry yields TypeError. Assertion-only failures identify version gate.
        result[name] = {'code': code[0], 'assertion': "name: 'AssertionError'" in block,
                        'diagnostic': block}
    return result


def expected_diagnostic(row, case):
    text = row.get('diagnostic', '')
    if case == 'signals':
        return row.get('code') == 'ERR_ASSERTION' and 'undefined !== 1' in text
    return ((row.get('code') == 'ERR_TEST_FAILURE' and "Cannot read properties of null (reading '" in text
             and any("reading '" + key + "')" in text for key in ('sessionId', 'runId')))
            or (row.get('code') == 'ERR_ASSERTION' and 'managed caller flag defaults off' in text))


def accepted(run, case, arm):
    config = CASES[case]
    expected = (set() if arm == 'fixed' else CALLER_FAILURES if case == 'caller' else
                {SIGNALS_VERSION, SIGNALS_FACT} if arm == 'baseline' else {SIGNALS_VERSION})
    count = len(expected)
    actual = run.get('protocolFailures', {})
    return (not run.get('protocolError') and run.get('exitCode') == (0 if arm == 'fixed' else 1)
            and run.get('counts') == {'tests': config['tests'], 'pass': config['tests'] - count,
                                     'fail': count, 'cancelled': 0, 'skipped': 0, 'todo': 0}
            and run.get('moduleHookHits') == 1 and set(actual) == expected
            and all(expected_diagnostic(row, case) for row in actual.values()))


def execute(common, node, script, prefix, work, label, timeout):
    # Reuse environment isolation, absolute external TEMP, timeout, full output and
    # hook protocol. Its terminal-specific numeric assertion parser is replaced by
    # the explicit protocol-failure parser; counts/hook errors remain fatal.
    result = common.execute(node, script, prefix, work, label, timeout)
    try:
        result.pop('error', None)
        if result.get('exitCode') is None:
            raise ValueError('test timeout')
        result['counts'] = common.tap_counts(result['stdout'])
        hooks = re.findall(r'^# REVIEWED_TERMINAL_HOOK (.+)$', result['stdout'], re.M)
        if len(hooks) != 1:
            raise ValueError('Missing/duplicate module hook')
        result.update(json.loads(hooks[0]))
        result['protocolFailures'] = failures(result['stdout'])
    except (ValueError, KeyError) as error:
        result['protocolError'] = str(error)
    return result


def validate(common, prefix, node, work, timeout, selected):
    chain = load(HERE / 'list-patch-drift.py', 'reviewed_protocol_chain')
    rt = chain.load_rtbuild(REPO)
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    for case, config in CASES.items():
        candidate = (HERE / config['candidate']).resolve(strict=True)
        if common.sha(candidate.read_bytes()) != config['sha256']:
            raise ValueError('Candidate frozen hash changed: ' + case)
        if config['original'] in ports and ports[config['original']].resolve() != candidate:
            raise ValueError('Port map disagrees with reviewed manifest')
        ports[config['original']] = candidate
    results = {}
    for case in selected:
        arms, rows = stage(chain, rt, prefix, ports, case)
        runs = {}
        for arm, overlay in arms.items():
            result = execute(common, node, script_for(prefix, overlay, case), prefix, work, case+'-'+arm, timeout)
            result['overlaySha256'] = {r: common.sha(s.encode('utf-8', errors='surrogateescape')) for r, s in sorted(overlay.items())}
            result['passed'] = accepted(result, case, arm)
            runs[arm] = result
        results[case] = {'candidate': CASES[case]['candidate'], 'candidateSha256': CASES[case]['sha256'],
                         'fixtureSha256': common.sha((HERE/CASES[case]['fixture']).read_bytes()),
                         'predecessors': rows, 'arms': runs, 'passed': all(r['passed'] for r in runs.values())}
    peer = REPO / 'runtime/tests/fixtures/phone-caller-mcp.mjs'
    return {'cases': results, 'peerSha256': common.sha(peer.read_bytes()),
            'runnerSha256': common.sha(Path(__file__).read_bytes()),
            'helperSha256': common.sha((HERE/'validate-reviewed-terminal.py').read_bytes()),
            'sharedWalkerSha256': common.sha((HERE/'list-patch-drift.py').read_bytes()),
            'portMapSha256': common.sha((HERE/'port-map.txt').read_bytes()),
            'passed': all(r['passed'] for r in results.values())}


def absolute(value):
    path = Path(value)
    if not path.is_absolute():
        raise argparse.ArgumentTypeError('Absolute path required')
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'report', 'work-dir'):
        parser.add_argument('--'+name, type=absolute, required=True)
    parser.add_argument('--case', choices=['all', *CASES], default='all')
    parser.add_argument('--timeout', type=float, default=60)
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve(strict=True)
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0 or report.is_relative_to(prefix) or work.is_relative_to(prefix):
        parser.error('Positive timeout and external report/work-dir required')
    common = load(HERE/'validate-reviewed-terminal.py', 'reviewed_protocol_common')
    before_hash, before = common.fingerprint(prefix)
    doc = {'schema':1,'scope':'Finite caller native/PTC real stdio and companion bridge/pipeline; no lifecycle retry, device or real bash runner proof',
           'prefix':str(prefix),'node':str(node),'nodeSha256':common.sha(node.read_bytes()),'prefixBeforeSha256':before_hash,'passed':False}
    try:
        version=json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version!='0.2.3-alpha.2':raise ValueError('Requires alpha.2 prefix')
        work.mkdir(parents=True,exist_ok=True)
        selected=list(CASES) if args.case=='all' else [args.case]
        doc['selectedCases']=selected;doc['validation']=validate(common,prefix,node,work,args.timeout,selected)
    except (Exception,SystemExit) as error:doc['error']=str(error)
    finally:
        after_hash,after=common.fingerprint(prefix);doc['prefixAfterSha256']=after_hash;doc['prefixUnchanged']=before==after
        doc['changedPaths']=[p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
    doc['passed']=not doc.get('error') and doc['prefixUnchanged'] and doc.get('validation',{}).get('passed',False)
    report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')
    print(json.dumps({'passed':doc['passed'],'prefixUnchanged':doc['prefixUnchanged'],'report':str(report)}))
    return 0 if doc['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
