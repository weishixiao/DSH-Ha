#!/usr/bin/env python3
"""Read-only terminal readiness clock acceptance; full predecessor overlay in memory.

Runs the unchanged runtime/tests/terminal-readiness-clock.test.mjs twice: the
baseline arm (pristine target) must fail exactly the R1 wall-jump test, the
patched arm (reviewed candidate applied) must pass 7/7. Only the explicit report
and external work directory are written. No prefix copy, junction, package
install, credentials or on-disk engine patching is involved.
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
ORIGINAL = 'zzzzzzzzzz-terminal-readiness-clock.diff'
CANDIDATE = 'zzzzzzzzzz-terminal-readiness-clock-alpha2.diff'
TARGET = 'node_modules/@deepseek-ai/dsh-terminal-bash/lib/index.js'
TEST = REPO / 'runtime/tests/terminal-readiness-clock.test.mjs'
EXPECTED_TEST_SHA256 = '4ca096051d5a2f5069b4e234ef48c8dd8d595d5644737dd658e3f3cfdf8b43cb'
WALL_JUMP_TESTS = (
    'terminal readiness clock: R1 forward wall jump cannot end silence early',
    'terminal readiness clock: R2 backward wall jump cannot prolong silence',
    'terminal readiness clock: R3 forward wall jump preserves the 150ms exact readiness gate',
    'terminal readiness clock: R4 backward wall jump preserves the 150ms exact readiness gate',
    'terminal readiness clock: R5 complete prompt survives a following wall rollback',
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_chain():
    spec = importlib.util.spec_from_file_location('reviewed_terminal_clock_chain', HERE / 'list-patch-drift.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fingerprint(prefix):
    """Hash all regular files plus link identities, without following directory links."""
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


def stage(chain, rt, prefix, ports, candidate):
    """One shared strict stop_before call; both arms derive from this snapshot."""
    overlay = {}
    rows = chain.walk(rt, REPO, prefix, 'ohos', ports=ports,
                      stop_before=ORIGINAL, strict_ports=True, overlay_out=overlay)
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != TARGET or not parsed[0][1]:
        raise ValueError('Candidate must have exactly the terminal target and nonempty hunks')
    raw = overlay.get(TARGET)
    if raw is None:
        raw = (prefix / TARGET).read_text(encoding='utf-8', errors='surrogateescape')
    if 'performance.now()' in raw:
        raise ValueError('Baseline already contains the monotonic clock port')
    baseline = dict(overlay)
    baseline[TARGET] = raw
    patched = dict(baseline)
    patched[TARGET] = rt.apply_hunks(raw, parsed[0][1], candidate.name)
    return {'baseline': baseline, 'patched': patched}, rows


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
            + "process.on('exit',()=>{console.log('# REVIEWED_TERMINAL_CLOCK_HOOK '+JSON.stringify({moduleHookHits:hits,loadedOverlayUrls:[...loaded]}));"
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


def failure_records(output):
    """Parse named failures; every failure must be a wall-clock ERR_ASSERTION."""
    records = {}
    for match in re.finditer(r'^not ok \d+ - ([^\n]+)\n(.*?)(?=^# Subtest:|^1\.\.\d+|\Z)', output, re.MULTILINE | re.DOTALL):
        name, block = match.groups()
        if name in records:
            raise ValueError('Duplicate failure record: ' + name)
        if "code: 'ERR_ASSERTION'" not in block:
            raise ValueError('Failure without ERR_ASSERTION (wall-clock assertion expected): ' + name)
        if 'TypeError' in block:
            raise ValueError('Unexpected TypeError in failure block: ' + name)
        records[name] = True
    return records


def accepted(run, label):
    if run.get('error'):
        return False
    expected = {'tests': 7, 'pass': 7 if label == 'patched' else 2,
                'fail': 0 if label == 'patched' else 5,
                'cancelled': 0, 'skipped': 0, 'todo': 0}
    if run.get('exitCode') != (0 if label == 'patched' else 1):
        return False
    if run.get('counts') != expected:
        return False
    if run.get('moduleHookHits') != 1:
        return False
    if label == 'patched':
        if run.get('failures') != {}:
            return False
        return True
    failures = run.get('failures', {})
    if set(failures) != set(WALL_JUMP_TESTS):
        return False
    return True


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
            result['failures'] = failure_records(proc.stdout)
            hooks = re.findall(r'^# REVIEWED_TERMINAL_CLOCK_HOOK (.+)$', proc.stdout, re.MULTILINE)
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
    test_bytes = TEST.read_bytes()
    if sha(test_bytes) != EXPECTED_TEST_SHA256:
        # Accept the repo's raw bytes only when their canonical LF form is the reviewed fixture.
        canonical = sha(test_bytes.replace(b'\r\n', b'\n'))
        if canonical != EXPECTED_TEST_SHA256:
            raise ValueError('Original seven-test fixture hash changed (raw %s, canonical %s); review before accepting'
                             % (sha(test_bytes), canonical))
    chain = load_chain()
    rt = chain.load_rtbuild(REPO)
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    if ORIGINAL in ports and ports[ORIGINAL].resolve() != candidate.resolve():
        raise ValueError('Port map disagrees with reviewed terminal clock candidate')
    arms, predecessors = stage(chain, rt, prefix, ports, candidate)
    results = {}
    for label, overlay in arms.items():
        result = execute(node, script_for(prefix, overlay, TEST), prefix, work, label, timeout)
        result['overlaySha256'] = {r: sha(s.encode('utf-8', errors='surrogateescape'))
                                   for r, s in sorted(overlay.items())}
        result['passed'] = accepted(result, label)
        results[label] = result
    return {'candidateSha256': sha(candidate.read_bytes()),
            'testSha256': sha(test_bytes),
            'testSha256CanonicalLF': sha(test_bytes.replace(b'\r\n', b'\n')),
            'test': str(TEST),
            'runnerSha256': sha(Path(__file__).read_bytes()),
            'sharedWalkerSha256': sha((HERE / 'list-patch-drift.py').read_bytes()),
            'portMapSha256': sha((HERE / 'port-map.txt').read_bytes()),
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
    parser.add_argument('--timeout', type=float, default=60)
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve(strict=True)
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0 or report.is_relative_to(prefix) or work.is_relative_to(prefix):
        parser.error('Positive timeout and report/work-dir outside prefix required')
    document = {'schema': 1, 'scope': 'Terminal readiness clock acceptance with full predecessor overlay loaded in memory',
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
