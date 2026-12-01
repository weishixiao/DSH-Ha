#!/usr/bin/env python3
"""Strict, read-only acceptance for six reviewed OHOS candidate groups.

Node registerHooks loads complete predecessor/candidate modules in memory. This
is finite desktop module acceptance, not a complete OHOS runtime/device gate.
All CLI paths are absolute; only report/work-dir outside prefix may be written.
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
    'mcp-start-close': ('ohos-mcp-start-close.diff', 'ohos-mcp-start-close-alpha2.diff',
                        'reviewed-ohos-mcp-start-close.test.mjs', 2),
    'workspace-changes': ('ohos-workspace-changes.diff', 'ohos-workspace-changes-alpha2.diff',
                          'reviewed-ohos-workspace-changes.test.mjs', 2),
    'client-hmr-idle': ('ohos-client-hmr-idle.diff', 'ohos-client-hmr-idle-alpha2.diff',
                        'reviewed-ohos-hmr-idle.test.mjs', 4),
    'network-transport': ('ohos-network-transport.diff', 'ohos-network-transport-alpha2.diff',
                          'reviewed-ohos-network.test.mjs', 7),
    'web-converter-lazy': ('ohos-web-converter-lazy.diff', 'ohos-web-converter-lazy-alpha2.diff',
                           'reviewed-ohos-web-converter.test.mjs', 3),
    'market-git-unavailable': ('ohos-market-git-unavailable.diff', 'ohos-market-git-unavailable-alpha2.diff',
                               'reviewed-ohos-market-git.test.mjs', 4),
}
TARGETS = {
    'mcp-start-close': ('node_modules/@modelcontextprotocol/client/dist/stdio.mjs',
                        'node_modules/@modelcontextprotocol/client/dist/stdio.cjs'),
    'workspace-changes': ('node_modules/@deepseek-ai/dsh-workspace-changes/lib/index.js',),
    'client-hmr-idle': ('node_modules/@deepseek-ai/dsh-client-hmr/lib/index.js',),
    'network-transport': ('node_modules/@deepseek-ai/dsh-http-proxy/lib/index.js',
                          'node_modules/@deepseek-ai/dsh-web-fetch-http/lib/index.js'),
    'web-converter-lazy': ('node_modules/@deepseek-ai/dsh-tool-web/lib/index.js',),
    'market-git-unavailable': ('node_modules/@deepseek-ai/dsh-plugin-market/lib/index.js',),
}


def load_chain():
    spec = importlib.util.spec_from_file_location('reviewed_ohos_chain', HERE / 'list-patch-drift.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fingerprint(prefix):
    files = {}
    for path in sorted(prefix.rglob('*')):
        if path.is_file():
            digest = hashlib.sha256()
            with path.open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(block)
            files[path.relative_to(prefix).as_posix()] = digest.hexdigest()
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(), files


def counts(output):
    values = {}
    for key in ('tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'):
        matches = re.findall(r'^# ' + key + r' (\d+)\s*$', output, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError('Missing or duplicate TAP count: ' + key)
        values[key] = int(matches[0])
    return values


def accepted(run, expected):
    return not run.get('error') and run.get('exitCode') == 0 and run.get('counts') == {
        'tests': expected, 'pass': expected, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 0,
    }


def module_hits_match(run, prefix, targets):
    expected = {unquote((prefix / rel).as_uri()).casefold(): 1 for rel in targets}
    return run.get('requiredModuleHookHits') == expected


def market_boundary_passed(run):
    evidence = run.get('marketBoundary', {})
    return (evidence.get('execaLoads') == 1 and evidence.get('execaCalls') == 6
            and evidence.get('spawnAttempts') == 0
            and any(row.get('specifier') == 'execa' and row.get('parentURL')
                    for row in evidence.get('resolutions', [])))


def clean_environment():
    # Allow only OS process-launch necessities. No credentials, Node injection,
    # proxy settings or inherited test/prefix selectors enter the fixture process.
    allowed = {'PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP',
               'LANG', 'LC_ALL'}
    return {k: v for k, v in os.environ.items() if k.upper() in allowed}


def execute(node, script, work, timeout, *, syntax=False, commonjs=False):
    argv = [str(node)]
    if syntax:
        argv += ['--check', '--input-type=' + ('commonjs' if commonjs else 'module'), '-']
    else:
        argv += ['--test-reporter=tap', '--input-type=module', '-']
    try:
        run = subprocess.run(argv, input=script, encoding='utf-8', errors='replace',
                             capture_output=True, cwd=work, env=clean_environment(), timeout=timeout)
        result = {'argv': argv, 'scriptSha256': hashlib.sha256(script.encode()).hexdigest(),
                  'exitCode': run.returncode, 'stdout': run.stdout, 'stderr': run.stderr}
        if not syntax:
            try:
                result['counts'] = counts(run.stdout)
                records = re.findall(r'^# REVIEWED_OHOS_HOOK (.+)$', run.stdout, re.MULTILINE)
                if len(records) != 1:
                    raise ValueError('Missing or duplicate module-hook evidence')
                result.update(json.loads(records[0]))
                boundaries = re.findall(r'^(?:# )+REVIEWED_MARKET_BOUNDARY (.+)$', run.stdout, re.MULTILINE)
                if len(boundaries) > 1:
                    raise ValueError('Duplicate market boundary evidence')
                if boundaries:
                    result['marketBoundary'] = json.loads(boundaries[0])
            except (ValueError, json.JSONDecodeError) as error:
                result['error'] = str(error)
        return result
    except subprocess.TimeoutExpired:
        return {'argv': argv, 'exitCode': None, 'error': 'test timeout', 'timeoutSeconds': timeout}


def instrumentation_for(target, *, workspace=False, market=False):
    export = 'workspaceTemporaryRoot' if workspace else 'RepositoryCache' if market else None
    return ([] if export is None else [
        {'target': target, 'kind': 'append-export', 'export': export,
         'scope': 'test visibility only; original methods and branch bodies unchanged'}])


def script_for(prefix, overlay, target, fixture, *, workspace=False, market=False, required_targets=None):
    modules = {}
    for relative, source in overlay.items():
        if not relative.endswith(('.js', '.mjs', '.cjs')):
            continue
        if relative == target:
            for change in instrumentation_for(target, workspace=workspace, market=market):
                source += '\nexport { ' + change['export'] + ' };\n'
        modules[unquote((prefix / relative).as_uri()).casefold()] = {
            'format': 'commonjs' if relative.endswith('.cjs') else 'module', 'source': source,
        }
    wanted = unquote((prefix / target).as_uri()).casefold()
    required = [unquote((prefix / rel).as_uri()).casefold() for rel in (required_targets or [target])]
    return ("import { registerHooks } from 'node:module';\n"
            + 'const modules = ' + json.dumps(modules, ensure_ascii=True) + ';\n'
            + 'const wanted = ' + json.dumps(wanted) + '; let hits = 0; const loaded = new Set();\n'
            + 'const requiredHits = Object.fromEntries(' + json.dumps(required) + '.map(url=>[url,0]));\n'
            + "registerHooks({load(url, context, next){const key=decodeURIComponent(url).toLowerCase();"
              "if(Object.hasOwn(modules,key)){loaded.add(key);if(key===wanted)hits++;"
              "if(Object.hasOwn(requiredHits,key))requiredHits[key]++;"
              "return {...modules[key],shortCircuit:true};}return next(url,context);}});\n"
            + 'process.env.REVIEWED_OHOS_MODULE=' + json.dumps((prefix / target).as_uri()) + ';\n'
            + 'await import(' + json.dumps(fixture.as_uri()) + ');\n'
            + "process.on('exit',()=>{console.log('# REVIEWED_OHOS_HOOK '+JSON.stringify({moduleHookHits:hits,requiredModuleHookHits:requiredHits,loadedOverlayUrls:[...loaded]}));"
              "if(hits!==1||Object.values(requiredHits).some(count=>count!==1)){console.error('CANDIDATE_HOOK_MISS',hits);process.exitCode=1;}});\n")


def stage(chain, rt, prefix, ports, original, candidate):
    overlay = {}
    predecessors = chain.walk(rt, REPO, prefix, 'ohos', ports=ports,
                              strict_ports=True, stop_before=original, overlay_out=overlay)
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    targets = [relative for relative, _ in parsed]
    if not targets or len(targets) != len(set(targets)) or any(not hs for _, hs in parsed):
        raise ValueError('Empty or repeated candidate file header: ' + candidate.name)
    # Stage every file before running any syntax/behavior check: multi-file ports
    # are never considered applied based on one successful file.
    staged = {}
    for relative, hunks in parsed:
        raw = overlay.get(relative)
        if raw is None:
            raw = (prefix / relative).read_text(encoding='utf-8', errors='surrogateescape')
        staged[relative] = rt.apply_hunks(raw, hunks, candidate.name)
    overlay.update(staged)
    return overlay, staged, predecessors


def validate(prefix, node, work, timeout):
    chain = load_chain()
    rt = chain.load_rtbuild(REPO)
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    # The fixed reviewed manifest is explicit, not a filename guess. It permits
    # acceptance before the lead promotes these entries into the shared map.
    for original, basename, _, _ in CASES.values():
        candidate = (HERE / basename).resolve(strict=True)
        if original in ports and ports[original] != candidate:
            raise ValueError('Port map disagrees with reviewed manifest: ' + original)
        ports[original] = candidate
    rows = []
    for name, (original, basename, fixture_name, expected) in CASES.items():
        candidate = ports.get(original)
        if candidate is None or candidate.name != basename:
            raise ValueError('Reviewed candidate must be explicitly registered: ' + original)
        fixture = HERE / fixture_name
        overlay, staged, predecessors = stage(chain, rt, prefix, ports, original, candidate)
        syntax = {rel: execute(node, source, work, timeout, syntax=True, commonjs=rel.endswith('.cjs'))
                  for rel, source in staged.items()}
        targets = sorted(staged)
        if set(targets) != set(TARGETS[name]):
            raise ValueError('Unexpected reviewed candidate targets: ' + name)
        behavior = {}
        run_targets = TARGETS[name][:1] if name == 'network-transport' else targets
        for target in run_targets:
            required = TARGETS[name] if name == 'network-transport' else [target]
            script = script_for(prefix, overlay, target, fixture, workspace=name == 'workspace-changes',
                                market=name == 'market-git-unavailable', required_targets=required)
            behavior[target] = execute(node, script, work, timeout)
        required_dependency = unquote((prefix / 'node_modules/@deepseek-ai/cordis/lib/index.js').as_uri()).casefold()
        behavior_passed = all(accepted(r, expected) and r.get('moduleHookHits') == 1
                              and module_hits_match(r, prefix, TARGETS[name] if name == 'network-transport' else [target])
                              for target, r in behavior.items())
        if name == 'client-hmr-idle':
            behavior_passed = behavior_passed and all(
                required_dependency in r.get('loadedOverlayUrls', []) for r in behavior.values())
        if name == 'market-git-unavailable':
            behavior_passed = behavior_passed and all(market_boundary_passed(r) for r in behavior.values())
        rows.append({'name': name, 'original': original, 'candidate': str(candidate),
                     'candidateSha256': hashlib.sha256(candidate.read_bytes()).hexdigest(),
                     'fixture': str(fixture), 'fixtureSha256': hashlib.sha256(fixture.read_bytes()).hexdigest(),
                     'stagedSha256': {r: hashlib.sha256(s.encode()).hexdigest() for r, s in staged.items()},
                     'overlaySha256': {r: hashlib.sha256(s.encode()).hexdigest() for r, s in overlay.items()},
                     'predecessors': predecessors, 'syntax': syntax, 'behavior': behavior,
                     'instrumentation': [change for target in targets for change in instrumentation_for(
                         target, workspace=name == 'workspace-changes', market=name == 'market-git-unavailable')],
                     'controlledBoundaries': (['target module execa import: recording successful Git responses',
                                               'target module filesystem imports: existing repository and empty directory walks; no writes',
                                               'global fetch: outbound tripwire'] if name == 'market-git-unavailable' else []),
                     'expectedTestsPerModule': expected,
                     'passed': all(r['exitCode'] == 0 for r in syntax.values()) and behavior_passed})
    return rows


def input_fingerprint(node):
    paths = {Path(__file__).resolve(), node, HERE / 'list-patch-drift.py', HERE / 'port-map.txt',
             REPO / 'runtime/lib/rtbuild.py', REPO / 'runtime/patches/series', REPO / 'runtime/patches/pins.json'}
    paths.update((REPO / 'runtime/patches').glob('*.diff'))
    chain = load_chain()
    paths.update(chain.load_ports(HERE / 'port-map.txt', REPO).values())
    for _, candidate, fixture, _ in CASES.values():
        paths.update((HERE / candidate, HERE / fixture))
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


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
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve(strict=True)
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if report.is_relative_to(prefix) or work.is_relative_to(prefix):
        parser.error('Report and work directory must be outside prefix')
    document = {'schema': 1, 'scope': 'Finite desktop MCP ESM/CJS, workspace, HMR lifecycle, stubbed network, real Web converter and market Git methods with controlled IO; not full OHOS/device proof',
                'prefix': str(prefix), 'node': str(node), 'repo': str(REPO), 'cases': [], 'passed': False}
    before_hash, before = fingerprint(prefix)
    document['prefixBeforeSha256'] = before_hash
    inputs_before = None
    try:
        inputs_before = input_fingerprint(node)
        document['inputsBeforeSha256'] = inputs_before
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires 0.2.3-alpha.2 prefix')
        document['dshVersion'] = version
        work.mkdir(parents=True, exist_ok=True)
        document['cases'] = validate(prefix, node, work, args.timeout)
    except (Exception, SystemExit) as error:
        document['error'] = str(error)
    finally:
        after_hash, after = fingerprint(prefix)
        document['prefixAfterSha256'] = after_hash
        document['prefixUnchanged'] = before == after
        document['changedPaths'] = [p for p in sorted(before.keys() | after.keys()) if before.get(p) != after.get(p)]
        try:
            inputs_after = input_fingerprint(node)
            document['inputsAfterSha256'] = inputs_after
            document['inputsUnchanged'] = inputs_before is not None and inputs_before == inputs_after
        except (Exception, SystemExit) as error:
            document['inputsUnchanged'] = False
            document['inputHashError'] = str(error)
    document['passed'] = (not document.get('error') and document['prefixUnchanged']
                          and document['inputsUnchanged']
                          and len(document['cases']) == len(CASES)
                          and all(row['passed'] for row in document['cases']))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(document, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': document['passed'], 'prefixUnchanged': document['prefixUnchanged'], 'report': str(report)}))
    return 0 if document['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
