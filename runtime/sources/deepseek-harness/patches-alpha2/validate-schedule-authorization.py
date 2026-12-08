#!/usr/bin/env python3
"""Validate the alpha.2 schedule-authorization port with the actual service and tool bodies."""
import argparse, hashlib, importlib.util, json, os, pathlib, shutil, subprocess

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[3]
WORK = (pathlib.Path(os.environ.get('RUNNER_TEMP') or '.') / 'agent13-schedule-auth-work').resolve()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def chain_state(rt, tree, rel, repo, skip):
    """Replay strictly the ordered walk BEFORE the target patch, using the port map.

    A registered port that fails to apply is a hard error; an original patch that
    is not ported yet stays blocked and is recorded, then skipped.
    """
    pins = json.loads((repo / 'runtime/patches/pins.json').read_text(encoding='utf-8'))
    ohos = set(pins['targetSets']['ohos'])
    series = [l.strip() for l in (repo / 'runtime/patches/series').read_text(encoding='utf-8').splitlines() if l.strip()]
    ports_dir = repo / 'runtime/sources/deepseek-harness/patches-alpha2'
    port_map = {}
    map_file = ports_dir / 'port-map.txt'
    if map_file.is_file():
        for line in map_file.read_text(encoding='utf-8').splitlines():
            if line.strip():
                k, v = line.split('=', 1)
                port_map[k] = ports_dir / v
    raw = (tree / rel).read_text(encoding='utf-8', errors='surrogateescape')
    for name in series:
        if name not in ohos:
            continue
        if name == skip:
            break  # strictly replay only the part before the target
        src = port_map.get(name) or (repo / 'runtime/patches' / name)
        if not src.is_file():
            continue
        registered = name in port_map
        try:
            for r, hunks in rt.parse_unified_diff(src.read_text(encoding='utf-8')):
                if r != rel:
                    continue
                raw = rt.apply_hunks(raw, hunks, name)
        except SystemExit as error:
            if registered:
                raise SystemExit('registered port %s failed on the chain state for %s: %s' % (name, rel, error))
            print('recorded blocked original (not ported yet):', name)
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=pathlib.Path, required=True)
    parser.add_argument('--node', required=True)
    parser.add_argument('--report', type=pathlib.Path, required=True)
    args = parser.parse_args()
    prefix = args.prefix.resolve(strict=True)
    version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
    if version != '0.2.3-alpha.2':
        parser.error('requires alpha.2 prefix')
    rt = load('rt', REPO / 'runtime/lib/rtbuild.py')
    tree = prefix
    patch = HERE / 'zzzzzzzzz-schedule-authorization-alpha2.diff'
    parsed = rt.parse_unified_diff(patch.read_text(encoding='utf-8'))
    rels = sorted({r for r, _ in parsed})
    before_bytes = {rel: (tree / rel).read_bytes() for rel in rels}
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    (WORK / 'schedule-auth' / 'modules').mkdir(parents=True)
    for rel in rels:
        raw = chain_state(rt, tree, rel, REPO, 'zzzzzzzz-schedule-authorization.diff')
        hunks = [h for r, hs in parsed if r == rel for h in hs]
        staged = rt.apply_hunks(raw, hunks, patch.name)
        parts = rel.split('/')
        name = parts[-3] + '-' + parts[-1].replace('.js', '.mjs')
        (WORK / 'schedule-auth' / 'modules' / name).write_text(staged, encoding='utf-8', newline='\n')
    syntaxes = {}
    for rel in rels:
        parts = rel.split('/')
        name = parts[-3] + '-' + parts[-1].replace('.js', '.mjs')
        module = WORK / 'schedule-auth' / 'modules' / name
        check = subprocess.run([args.node, '--check', str(module)], capture_output=True, text=True)
        syntaxes[rel] = check.returncode
        if check.returncode != 0:
            print('SYNTAX FAIL', rel, check.stderr[:300])
    env = dict(os.environ, DSH_PREFIX=str(prefix),
               SA_MODULE=str(WORK / 'schedule-auth' / 'modules' / 'dsh-schedule-index.mjs'),
               TS_MODULE=str(WORK / 'schedule-auth' / 'modules' / 'dsh-tool-schedule-index.mjs'))
    tests = subprocess.run([args.node, '--test', '--test-reporter=tap', str(HERE / 'schedule-authorization-alpha2.test.mjs')],
                           env=env, capture_output=True, text=True, timeout=300)
    unchanged = all((tree / rel).read_bytes() == before_bytes[rel] for rel in rels)
    passed = unchanged and all(code == 0 for code in syntaxes.values()) and tests.returncode == 0
    report = {'schema': 1, 'dshVersion': version, 'passed': passed, 'prefixUnchanged': unchanged,
              'patchSha256': hashlib.sha256(patch.read_bytes()).hexdigest(),
              'syntax': syntaxes,
              'preservedContract': 'separate explicit authorization before any task write, deny-all answer variants, immutable reviewed candidate, post-review state recheck, caller/service/timeout cancellation, tool boundary stable error, remote create/edit need nothing',
              'tests': {'exitCode': tests.returncode, 'output': tests.stdout, 'stderr': tests.stderr}}
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps({'passed': passed, 'prefixUnchanged': unchanged, 'tests': tests.returncode}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
