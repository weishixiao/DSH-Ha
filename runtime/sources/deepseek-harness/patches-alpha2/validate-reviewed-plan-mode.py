#!/usr/bin/env python3
"""Read-only plan-mode acceptance; full predecessor overlay and both candidates in memory.

Runs the memory-only reviewed-plan-mode.test.mjs (five cases) on three arms:
the baseline (pristine target) must fail exactly the failed-command case, the
fixed arm (pending-restore plus failed-command candidates applied) must pass
5/5, and the negative arm (failed-command fold reverted) must fail that case
again. Only the explicit report and external work directory are written. No
prefix copy, junction, package install, credentials or on-disk engine patching.
Memory coverage proves the wanted/pending boundary semantics only; it does NOT
prove resume (see the report).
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
ORIGINAL = 'zzzzzzzzzzzz-plan-pending-restore.diff'
PENDING_ORIGINAL = 'zzzzzzzzzzzzz-plan-failed-command-pending.diff'
CANDIDATE = 'zzzzzzzzzzzz-plan-pending-restore-alpha2.diff'
PENDING_CANDIDATE = 'zzzzzzzzzzzzz-plan-failed-command-pending-alpha2.diff'
TARGET = 'node_modules/@deepseek-ai/dsh-plan-mode/lib/index.js'
TEST = REPO / 'runtime/tests/reviewed-plan-mode.test.mjs'
EXPECTED_TEST_SHA256 = 'a826c756ad1bd39e4d6d2471f96f11866ea8334d38f230970b6a80697c650dbd'
FAILED_CASE = 'failed later command preserves the successful queued selection'
PRISTINE_FOLD = 'const wanted = event.data.kind === "success" && state.running.wanted !== state.active ? state.running.wanted : null;'
FIXED_FOLD = 'const wanted = event.data.kind === "success" ? state.running.wanted !== state.active ? state.running.wanted : null : state.wanted;'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_chain():
    spec = importlib.util.spec_from_file_location('reviewed_plan_mode_chain', HERE / 'list-patch-drift.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fingerprint(prefix):
    files = {}
    for root, dirs, names in os.walk(prefix, followlinks=False):
        for name in sorted(dirs + names):
            path = Path(root) / name
            relative = path.relative_to(prefix).as_posix()
            if path.is_symlink() or path.is_junction():
                files[relative] = 'link:' + os.readlink(path)
            elif path.is_file():
                digest = hashlib.sha256()
                with path.open('rb') as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        digest.update(block)
                files[relative] = digest.hexdigest()
        dirs[:] = [name for name in dirs
                   if not (Path(root) / name).is_symlink() and not (Path(root) / name).is_junction()]
    return sha(json.dumps(files, sort_keys=True).encode()), files


def stage(chain, rt, prefix, ports, candidate, pending_candidate):
    """One shared strict stop_before call; all three arms derive from this snapshot."""
    overlay = {}
    rows = chain.walk(rt, REPO, prefix, 'ohos', ports=ports,
                      stop_before=ORIGINAL, strict_ports=True, overlay_out=overlay)
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != TARGET or not parsed[0][1]:
        raise ValueError('Candidate must have exactly the plan target and nonempty hunks')
    raw = overlay.get(TARGET)
    if raw is None:
        raw = (prefix / TARGET).read_text(encoding='utf-8', errors='surrogateescape')
    if 'pendingIntent(session)' in raw:
        raise ValueError('Baseline already contains the pendingIntent restore port')
    if FIXED_FOLD in raw:
        raise ValueError('Baseline already contains the failed-command preserve port')
    baseline = dict(overlay)
    baseline[TARGET] = raw
    patched = dict(baseline)
    patched[TARGET] = rt.apply_hunks(raw, parsed[0][1], candidate.name)
    pending_parsed = rt.parse_unified_diff(pending_candidate.read_text(encoding='utf-8'))
    pending_hunks = [h for r, hs in pending_parsed if r == TARGET for h in hs]
    if not pending_hunks:
        raise ValueError('Pending candidate must touch the plan target')
    patched[TARGET] = rt.apply_hunks(patched[TARGET], pending_hunks, pending_candidate.name)
    if FIXED_FOLD not in patched[TARGET]:
        raise ValueError('Patched arm lost the failed-command fold')
    negative = dict(patched)
    negative[TARGET] = negative[TARGET].replace(FIXED_FOLD, PRISTINE_FOLD, 1)
    if FIXED_FOLD in negative[TARGET]:
        raise ValueError('Negative mutation failed to revert the failed-command fold')
    return {'baseline': baseline, 'patched': patched, 'negative': negative}, rows


def clean_environment(prefix, private_temp):
    allowed = {'PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'LANG', 'LC_ALL'}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    env.update(DSH_PREFIX=str(prefix), TEMP=str(private_temp), TMP=str(private_temp),
               TMPDIR=str(private_temp))
    return env


def script_for(prefix, overlay, test):
    modules = {}
    for relative, source in overlay.items():
        if not relative.endswith(('.js', '.mjs', '.cjs')):
            continue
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
            + "process.on('exit',()=>{console.log('# REVIEWED_PLAN_MODE_HOOK '+JSON.stringify({moduleHookHits:hits,loadedOverlayUrls:[...loaded]}));"
              "if(hits!==1)process.exitCode=1;});\n"
            + 'await import(' + json.dumps(test.as_uri()) + ');\n')


def tap_counts(output):
    result = {}
    for key in ('tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'):
        values = re.findall(r'^# ' + key + r' (\d+)\s*$', output, re.MULTILINE)
        if len(values) != 1:
            raise ValueError('Missing or duplicate TAP counter: ' + key)
        result[key] = int(values[0])
    return result


def failure_names(output):
    records = {}
    for match in re.finditer(r'^not ok \d+ - ([^\n]+)\n', output, re.MULTILINE):
        name = match.group(1)
        if name in records:
            raise ValueError('Duplicate failure record: ' + name)
        records[name] = True
    return records


def accepted(run, label):
    if run.get('error'):
        return False
    expected = {'tests': 5, 'pass': 5 if label == 'patched' else 4,
                'fail': 0 if label == 'patched' else 1,
                'cancelled': 0, 'skipped': 0, 'todo': 0}
    if run.get('exitCode') != (0 if label == 'patched' else 1):
        return False
    if run.get('counts') != expected:
        return False
    if run.get('moduleHookHits') != 1:
        return False
    if label == 'patched':
        return run.get('failures') == {}
    return set(run.get('failures', {})) == {FAILED_CASE}


def execute(node, script, prefix, work, label, timeout):
    private_temp = (work / label).resolve()
    if private_temp.is_relative_to(prefix):
        raise ValueError('Temporary directory resolves inside prefix')
    private_temp.mkdir(parents=True, exist_ok=True)
    argv = [str(node), '--test-reporter=tap', '--input-type=module', '-']
    try:
        proc = subprocess.run(argv, input=script, encoding='utf-8', errors='replace',
                              capture_output=True, cwd=private_temp,
                              env=clean_environment(prefix, private_temp), timeout=timeout)
        result = {'argv': argv, 'exitCode': proc.returncode,
                  'stdout': proc.stdout, 'stderr': proc.stderr}
        try:
            result['counts'] = tap_counts(proc.stdout)
            result['failures'] = failure_names(proc.stdout)
            hooks = re.findall(r'^# REVIEWED_PLAN_MODE_HOOK (.+)$', proc.stdout, re.MULTILINE)
            if len(hooks) != 1:
                raise ValueError('Missing or duplicate target hook evidence')
            result.update(json.loads(hooks[0]))
        except (ValueError, json.JSONDecodeError) as error:
            result['error'] = str(error)
        return result
    except subprocess.TimeoutExpired:
        return {'argv': argv, 'exitCode': None, 'error': 'test timeout'}


def validate(prefix, node, work, timeout):
    candidate = HERE / CANDIDATE
    pending_candidate = HERE / PENDING_CANDIDATE
    test_bytes = TEST.read_bytes()
    if sha(test_bytes) != EXPECTED_TEST_SHA256:
        canonical = sha(test_bytes.replace(b'\r\n', b'\n'))
        if canonical != EXPECTED_TEST_SHA256:
            raise ValueError('Reviewed plan-mode fixture hash changed (raw %s, canonical %s); review before accepting'
                             % (sha(test_bytes), canonical))
    chain = load_chain()
    rt = chain.load_rtbuild(REPO)
    ports = dict(chain.load_ports(HERE / 'port-map.txt', REPO))
    # The pending candidate is not root-registered yet; map it explicitly in memory.
    ports[PENDING_ORIGINAL] = pending_candidate
    if ports.get(ORIGINAL, candidate).resolve() != candidate.resolve():
        raise ValueError('Port map disagrees with the reviewed plan-mode candidate')
    arms, predecessors = stage(chain, rt, prefix, ports, candidate, pending_candidate)
    results = {}
    for label, overlay in arms.items():
        result = execute(node, script_for(prefix, overlay, TEST), prefix, work, label, timeout)
        result['overlaySha256'] = {r: sha(s.encode('utf-8', errors='surrogateescape'))
                                   for r, s in sorted(overlay.items())}
        result['passed'] = accepted(result, label)
        results[label] = result
    return {'candidateSha256': sha(candidate.read_bytes()),
            'pendingCandidateSha256': sha(pending_candidate.read_bytes()),
            'testSha256': sha(test_bytes),
            'testSha256CanonicalLF': sha(test_bytes.replace(b'\r\n', b'\n')),
            'test': str(TEST),
            'runnerSha256': sha(Path(__file__).read_bytes()),
            'sharedWalkerSha256': sha((HERE / 'list-patch-drift.py').read_bytes()),
            'portMapSha256': sha((HERE / 'port-map.txt').read_bytes()),
            'coverage': 'memory-only: wanted/pending boundary semantics; does NOT prove resume or JSONL reopen',
            'predecessors': predecessors, 'arms': results,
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
    parser.add_argument('--timeout', type=float, default=120)
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve(strict=True)
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0 or report.is_relative_to(prefix) or work.is_relative_to(prefix):
        parser.error('Positive timeout and report/work-dir outside prefix required')
    document = {'schema': 1, 'scope': 'Plan-mode wanted/pending acceptance with full predecessor overlay and both candidates in memory',
                'prefix': str(prefix), 'node': str(node), 'passed': False}
    before_hash, before = fingerprint(prefix)
    document['prefixBeforeSha256'] = before_hash
    try:
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires 0.2.3-alpha.2 prefix')
        document['dshVersion'] = version
        work.mkdir(parents=True, exist_ok=True)
        document['validation'] = validate(prefix, node, work, args.timeout)
    except (Exception, SystemExit) as error:
        document['error'] = str(error)
    finally:
        after_hash, after = fingerprint(prefix)
        document['prefixAfterSha256'] = after_hash
        document['prefixUnchanged'] = before == after
        document['changedPaths'] = [p for p in sorted(before.keys() | after.keys()) if before.get(p) != after.get(p)]
    document['passed'] = (not document.get('error') and document['prefixUnchanged']
                          and document.get('validation', {}).get('passed', False))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(document, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': document['passed'], 'prefixUnchanged': document['prefixUnchanged'], 'report': str(report)}))
    return 0 if document['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
