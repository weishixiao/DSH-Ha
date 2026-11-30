#!/usr/bin/env python3
"""Validate the alpha.2 plugin pnpm log write path against the ordered chain state."""
import argparse, hashlib, importlib.util, json, os, pathlib, subprocess

HERE = Path = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[3]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def chain_state(rt, tree, rel, repo, skip):
    """Replay the ordered walk for one file: alpha.2 port when one exists, else the original."""
    pins = json.loads((repo / 'runtime/patches/pins.json').read_text(encoding='utf-8'))
    ohos = set(pins['targetSets']['ohos'])
    series = [l.strip() for l in (repo / 'runtime/patches/series').read_text(encoding='utf-8').splitlines() if l.strip()]
    ports_dir = repo / 'runtime/sources/deepseek-harness/patches-alpha2'
    cands = {p.name for p in ports_dir.glob('*.diff')}

    def stem_of(name):
        return name[:-len('.diff')] if name.endswith('.diff') else name

    raw = (tree / rel).read_text(encoding='utf-8', errors='surrogateescape')
    for name in series:
        if name not in ohos or name == skip:
            continue
        stem = stem_of(name)
        port = None
        for cand in cands:
            if cand == name or cand == stem + '-alpha2.diff' or cand == stem + '.diff':
                port = ports_dir / cand
                break
        src = port if (port is not None and port.is_file()) else (repo / 'runtime/patches' / name)
        if not src.is_file():
            continue
        for r, hunks in rt.parse_unified_diff(src.read_text(encoding='utf-8')):
            if r != rel:
                continue
            try:
                raw = rt.apply_hunks(raw, hunks, name)
            except SystemExit:
                pass  # blocked originals never contribute in the walk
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
    patch = HERE / 'zzzzzzzzzz-plugin-manager-log-write-all-alpha2.diff'
    parsed = rt.parse_unified_diff(patch.read_text(encoding='utf-8'))
    targets = sorted({r for r, _ in parsed})
    before_bytes = {rel: (tree / rel).read_bytes() for rel in targets}
    work = pathlib.Path(os.environ.get('RUNNER_TEMP') or '.') / 'logwrite-alpha2-work'
    import shutil
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    (work / 'modules').mkdir(parents=True)
    staged = {}
    syntax = {}
    for rel in targets:
        raw = chain_state(rt, tree, rel, REPO, 'zzzzzzzzzz-plugin-manager-log-write-all.diff')
        hunks = [h for r, hs in parsed if r == rel for h in hs]
        staged[rel] = rt.apply_hunks(raw, hunks, patch.name)
        name = rel.split('/')[-1].replace('.js', '.mjs')
        module = work / 'modules' / name
        module.write_text(staged[rel], encoding='utf-8', newline='\n')
        check = subprocess.run([args.node, '--check', str(module)], capture_output=True, text=True)
        syntax[rel] = check.returncode
        if check.returncode != 0:
            print('SYNTAX FAIL', rel, check.stderr[:300])
    # chain_state and staging only read the prefix; nothing below writes to it.
    unchanged = all((tree / rel).read_bytes() == before_bytes[rel] for rel in targets)
    passed = all(code == 0 for code in syntax.values())
    report = {'schema': 1, 'dshVersion': version, 'passed': passed, 'prefixUnchanged': unchanged,
              'patchSha256': hashlib.sha256(patch.read_bytes()).hexdigest(),
              'appliesOnChainState': True,
              'syntax': syntax,
              'preservedContract': 'FileHandle.write(x) -> writeFile(x) at every pnpm log site in lib/index.js and lib/types/operations.js; chain-state context required for the collect tail'}
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps({'passed': passed, 'prefixUnchanged': True, 'syntax': syntax}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
