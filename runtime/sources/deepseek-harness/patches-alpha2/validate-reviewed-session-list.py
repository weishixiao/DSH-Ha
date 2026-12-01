#!/usr/bin/env python3
"""Read-only session-list contract acceptance with real service APIs.

Twelve cases, unchanged core deletion seam, explicit candidate, per-original
shared strict snapshot. Synthetic errno injection wraps only the JSONL stat
binding; remaining fixture faults are explicit service-method test seams.
Real session files are confined to external per-arm work. No old reports merge.
Baseline failures are classified as missing isolation, not all assertion errors.
No native writer durability, POSIX chmod, Zstd decoding or WorkspaceRegistry proof.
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
ORIGINAL = 'zzzzzzzzzzzzzzzzzzzz-session-list-isolation.diff'
REL = 'node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/index.js'
SEAM = 'node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/dsh-go-deletion.mjs'
TEST = HERE / 'reviewed-session-list.test.mjs'
CORE = REPO / 'runtime/session-deletion/core.mjs'
DUPLICATE = 'all duplicate IDs excluded in either order; strict corruption and both physical revisions remain'
# These are actual feature-absence error paths, not synthetic baseline algorithms.
BASELINE_FAILURES = {
    'public tolerates typed identity mismatch; explicit stat/open stay typed and bytes unchanged': ('corrupt session log', 'ERR_TEST_FAILURE'),
    DUPLICATE: ('duplicate JSONL session id', 'ERR_TEST_FAILURE'),
    'flat layout tolerated by public list without priming strict root encoding': ('unsupported flat-file layout', 'ERR_TEST_FAILURE'),
    'entry EACCES isolated, unknown/resource errors and abort identity stay fatal': ('synthetic EACCES', 'EACCES'),
    'typed generation and retired-header faults are isolated': ('retired policy baseline fields', 'ERR_TEST_FAILURE'),
    'stat errno and historical revisions preserve unreadable versus missing states': ('injected EACCES', 'EACCES'),
    'individual project and generation-directory errno isolate only the affected item': ('project EPERM', 'EPERM'),
    'opposite compression is typed unsupported, isolated, and cannot prime strict cache': ('backend is configured for compression', 'ERR_TEST_FAILURE'),
    'strict child-catalog scan skips typed bad neighbors but not errno, unknown errors, or abort': ('does not match header id "wrong-open-identity"', 'ERR_ASSERTION'),
}


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha(data):
    return hashlib.sha256(data).hexdigest()


def failures(output):
    records = {}
    for match in re.finditer(r'^not ok \d+ - ([^\n]+)\n(.*?)(?=^  \.\.\.)', output, re.MULTILINE | re.DOTALL):
        name, block = match.groups()
        if name in records:
            raise ValueError('Duplicate failed case')
        records[name] = block
    return records


def accepted(run, arm):
    expected = {'baseline': (1, 3, 9), 'fixed': (0, 12, 0), 'negative': (1, 11, 1)}[arm]
    code, passed, failed = expected
    if run.get('error') or run.get('exitCode') != code:
        return False
    if run.get('counts') != {'tests': 12, 'pass': passed, 'fail': failed, 'skipped': 0, 'cancelled': 0, 'todo': 0}:
        return False
    if run.get('hookHits') != {'target': 1, 'core': 1}:
        return False
    if any(marker in run.get('stdout', '') + run.get('stderr', '') for marker in ('LOADER_HOOK_MISS', 'unhandledRejection', 'uncaughtException')):
        return False
    records = run.get('failures', {})
    if arm == 'fixed':
        return records == {}
    if arm == 'negative':
        block = records.get(DUPLICATE, '')
        return (set(records) == {DUPLICATE} and "code: 'ERR_ASSERTION'" in block
                and "name: 'AssertionError'" in block and 'ambiguous IDs must all be excluded' in block)
    if set(records) != set(BASELINE_FAILURES):
        return False
    strict_name = 'strict child-catalog scan skips typed bad neighbors but not errno, unknown errors, or abort'
    strict_block = records[strict_name]
    # The baseline open decoder throws old Error, not official corruption.
    if ("name: 'AssertionError'" not in strict_block or 'Caught error:' not in strict_block
            or re.search(r'^\s+Error: corrupt session log', strict_block, re.MULTILINE) is None
            or 'requested id "bad"' not in strict_block
            or 'wrong-open-identity' not in strict_block
            or "operator: 'rejects'" not in strict_block):
        return False
    return all(reason in records[name] and ("code: '" + errno + "'") in records[name]
               and 'ReferenceError' not in records[name] and 'TypeError' not in records[name]
               for name, (reason, errno) in BASELINE_FAILURES.items())


def negative_source(source):
    token = 'artifacts: artifacts.filter((artifact) => !duplicates.has(artifact.header.id))'
    if source.count(token) != 1:
        raise ValueError('Expected exactly one duplicate exclusion expression')
    return source.replace(token, 'artifacts', 1)


def stage(chain, rt, prefix, ports, candidate):
    overlay = {}
    rows = chain.walk(rt, REPO, prefix, 'ohos', ports=ports, stop_before=ORIGINAL,
                      strict_ports=True, overlay_out=overlay)
    if not any(row.get('patch') == 'zzzzzz-session-deletion.diff' and row.get('status') == 'applies' for row in rows):
        raise ValueError('Required real deletion predecessor did not apply')
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != REL or not parsed[0][1]:
        raise ValueError('Exactly one JSONL target with nonempty hunks required')
    raw = overlay.get(REL)
    if raw is None:
        raw = (prefix / REL).read_text(encoding='utf-8', errors='surrogateescape')
    fixed = rt.apply_hunks(raw, parsed[0][1], candidate.name)
    baseline = {**overlay, REL: raw, SEAM: CORE.read_text(encoding='utf-8')}
    return {'baseline': baseline, 'fixed': {**baseline, REL: fixed},
            'negative': {**baseline, REL: negative_source(fixed)}}, rows


def instrument_stat(source):
    needle = 'rm, stat, truncate } from "node:fs/promises";'
    if source.count(needle) != 1:
        raise ValueError('Stat injection import anchor changed')
    source = source.replace(needle, 'rm, stat as realStat, truncate } from "node:fs/promises";', 1)
    return source + '\nasync function stat(path,...args){const fault=globalThis.__sessionStatFault;if(fault&&path===fault.path)throw Object.assign(new Error("injected "+fault.code),{code:fault.code});return realStat(path,...args);}\n'


def script_for(prefix, overlay, work):
    sources = {**overlay, REL: instrument_stat(overlay[REL])}
    modules = {}
    for rel, source in sources.items():
        path = Path(rel)
        if path.is_absolute() or '..' in path.parts or not (prefix / path).resolve().is_relative_to(prefix):
            raise ValueError('Overlay path escapes prefix')
        if rel.endswith(('.js', '.mjs', '.cjs')):
            modules[unquote((prefix / rel).as_uri()).casefold()] = {'source': source, 'format': 'commonjs' if rel.endswith('.cjs') else 'module'}
    wanted = unquote((prefix / REL).as_uri()).casefold()
    seam = unquote((prefix / SEAM).as_uri()).casefold()
    return ("import {registerHooks} from 'node:module';\nconst modules=" + json.dumps(modules)
            + ';const wanted=' + json.dumps(wanted) + ';const seam=' + json.dumps(seam)
            + ';const hits={target:0,core:0};const loaded=new Set();\n'
            + "registerHooks({resolve(spec,ctx,next){if(spec==='./dsh-go-deletion.mjs'&&decodeURIComponent(ctx.parentURL??'').toLowerCase()===wanted)return{url:"
            + json.dumps((prefix / SEAM).as_uri()) + ",shortCircuit:true};return next(spec,ctx);},load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();if(Object.hasOwn(modules,key)){loaded.add(key);if(key===wanted)hits.target++;if(key===seam)hits.core++;return{...modules[key],shortCircuit:true};}return next(url,ctx);}});\n"
            + "process.on('exit',()=>{console.log('# REVIEWED_SESSION_LIST_HOOK '+JSON.stringify({hookHits:hits,loadedOverlayUrls:[...loaded]}));if(hits.target!==1||hits.core!==1){console.error('LOADER_HOOK_MISS');process.exitCode=1;}});\n"
            + 'process.env.REVIEWED_SESSION_LIST_WORK=' + json.dumps(str(work)) + ';\n'
            + 'await import(' + json.dumps(TEST.as_uri()) + ');\n')


def execute(common, node, script, prefix, work, timeout):
    work.mkdir(parents=True, exist_ok=False)
    env = common.clean_environment(prefix, work)
    env.update(DSH_TEST_PREFIX=str(prefix), REVIEWED_SESSION_LIST_WORK=str(work))
    argv = [str(node), '--test-reporter=tap', '--input-type=module', '-']
    try:
        proc = subprocess.run(argv, input=script, capture_output=True, text=True, encoding='utf-8',
                              errors='replace', cwd=work, env=env, timeout=timeout)
        run = {'argv': argv, 'cwd': str(work), 'environment': env, 'exitCode': proc.returncode,
               'stdout': proc.stdout, 'stderr': proc.stderr}
        try:
            run['counts'] = common.tap_counts(proc.stdout)
            run['failures'] = failures(proc.stdout)
            hooks = re.findall(r'^# REVIEWED_SESSION_LIST_HOOK (.+)$', proc.stdout, re.MULTILINE)
            if len(hooks) != 1:
                raise ValueError('Missing or duplicate hook evidence')
            run.update(json.loads(hooks[0]))
        except (ValueError, json.JSONDecodeError) as error:
            run['error'] = str(error)
        return run
    except subprocess.TimeoutExpired:
        return {'argv': argv, 'error': 'test timeout', 'exitCode': None}


def main(argv=None):
    common = load(HERE / 'validate-reviewed-terminal-clock.py', 'reviewed_session_common')
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'work-dir', 'report', 'candidate'):
        parser.add_argument('--' + name, type=common.absolute, required=True)
    parser.add_argument('--predecessor-map', type=common.absolute, help='Explicit map only; no default root map')
    parser.add_argument('--timeout', type=float, default=120)
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve(strict=True)
    work, report, candidate = args.work_dir.resolve(), args.report.resolve(), args.candidate.resolve(strict=True)
    for output in (work, report):
        if output.is_relative_to(prefix) or prefix.is_relative_to(output) or output.is_relative_to(REPO):
            parser.error('Output must be disjoint from prefix and outside checkout')
    if work.exists() or candidate.is_relative_to(work) or candidate == report or args.timeout <= 0:
        parser.error('Fresh work, immutable candidate and positive timeout required')
    chain = load(HERE / 'list-patch-drift.py', 'reviewed_session_chain')
    ports = chain.load_ports(args.predecessor_map.resolve(strict=True), REPO) if args.predecessor_map else {}
    if ORIGINAL in ports and ports[ORIGINAL] != candidate:
        parser.error('Explicit candidate disagrees with predecessor map')
    ports[ORIGINAL] = candidate
    paths = {'candidate': candidate, 'fixture': TEST, 'core': CORE, 'runner': Path(__file__),
             'walker': HERE / 'list-patch-drift.py', 'common': HERE / 'validate-reviewed-terminal-clock.py',
             'rtbuild': REPO / 'runtime/lib/rtbuild.py', 'series': REPO / 'runtime/patches/series',
             'pins': REPO / 'runtime/patches/pins.json', 'original': REPO / 'runtime/patches' / ORIGINAL}
    if args.predecessor_map:
        paths['predecessorMap'] = args.predecessor_map
    for name, path in ports.items():
        paths['substitution:' + name] = path
    input_before = {key: {'path': str(path), 'sha256': sha(path.read_bytes())} for key, path in paths.items()}
    prefix_hash, prefix_files = common.fingerprint(prefix)
    doc = {'schema': 1, 'passed': False, 'prefix': str(prefix), 'node': str(node),
           'scope': 'Twelve real persistence API cases; controlled method/stat errno injection; no full composition, native writer, historical public migration, Zstd decoding, WorkspaceRegistry or device acceptance',
           'prefixBeforeSha256': prefix_hash, 'inputsBefore': input_before}
    try:
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires alpha.2 input')
        work.mkdir(parents=True, exist_ok=False)
        doc['nodeVersion'] = subprocess.check_output([str(node), '--version'], text=True).strip()
        arms, rows = stage(chain, chain.load_rtbuild(REPO), prefix, ports, candidate)
        doc['predecessors'] = rows
        doc['arms'] = {}
        for arm, overlay in arms.items():
            run = execute(common, node, script_for(prefix, overlay, work / arm), prefix, work / arm, args.timeout)
            run['overlaySha256'] = {rel: sha(source.encode('utf-8', errors='surrogateescape')) for rel, source in sorted(overlay.items())}
            run['passed'] = accepted(run, arm)
            doc['arms'][arm] = run
    except (Exception, SystemExit) as error:
        doc['error'] = str(error)
    finally:
        after_hash, after_files = common.fingerprint(prefix)
        doc.update(prefixAfterSha256=after_hash, prefixUnchanged=prefix_files == after_files,
                   changedPaths=[p for p in sorted(prefix_files.keys() | after_files.keys()) if prefix_files.get(p) != after_files.get(p)])
        input_after = {key: {'path': str(path), 'sha256': sha(path.read_bytes())} for key, path in paths.items()}
        doc['inputsAfter'] = input_after
        doc['inputsUnchanged'] = input_before == input_after
    doc['passed'] = (not doc.get('error') and doc['prefixUnchanged'] and doc['inputsUnchanged']
                     and len(doc.get('arms', {})) == 3 and all(r['passed'] for r in doc['arms'].values()))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': doc['passed'], 'report': str(report)}))
    return 0 if doc['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
