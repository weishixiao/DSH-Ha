#!/usr/bin/env python3
"""Report which composition inputs a target DSH version still lacks.

`runtime/ohos/package/compose-runtime.py` refuses to run unless the composition
contract, the npm lock inputs and the patch pins all describe the version being
composed. Upgrading the engine therefore stalls there first. This script reads
those three sources and the built prefix, and prints the exact list of inputs
that are still bound to the old version.

Read-only: it never writes into the repository or the prefix.

Exit status: 0 when every input already matches, 1 when a blocker remains.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_REPO = HERE.parents[3]


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def item(name, status, detail, value=None):
    row = {'input': name, 'status': status, 'detail': detail}
    if value is not None:
        row['value'] = value
    return row


def check(repo, prefix, version, node_version):
    rows = []
    composition_path = repo / 'runtime/ohos/package/composition.json'
    composition = read_json(composition_path)
    rows.append(item('composition.dshVersion',
                     'ok' if composition.get('dshVersion') == version else 'stale',
                     'compose-runtime refuses a prefix whose version differs from this field',
                     composition.get('dshVersion')))
    rows.append(item('composition.nodeVersion',
                     'ok' if composition.get('nodeVersion') == node_version else 'stale',
                     'prepare-inputs refuses any other Node build',
                     composition.get('nodeVersion')))

    lock_directory = repo / 'runtime/locks' / ('dsh-' + version)
    lock_files = [lock_directory / 'package.json', lock_directory / 'package-lock.json']
    missing = [path.name for path in lock_files if not path.is_file()]
    rows.append(item('locks.dsh-' + version,
                     'ok' if not missing else 'missing',
                     'prepare-inputs runs npm ci from these locked inputs',
                     ', '.join(missing) if missing else 'present'))

    process_lock = repo / 'runtime/ohos/process/package-lock.json'
    rows.append(item('composition.processLock',
                     'ok' if process_lock.is_file() else 'missing',
                     'composed process prefix needs its own npm lock',
                     str(process_lock.relative_to(repo)) if process_lock.is_file() else 'absent'))

    pins = read_json(repo / 'runtime/patches/pins.json')
    pinned = sum(1 for patch in pins.get('patches', {}).values() if version in patch)
    target_sets = pins.get('targetSets', {})
    ohos = list(target_sets.get('ohos', []))
    unpinned = [name for name in ohos if version not in pins.get('patches', {}).get(name, {})]
    rows.append(item('pins.ohos.' + version,
                     'ok' if not unpinned else 'missing',
                     'every OH-selected patch needs a recorded before/after hash for this version',
                     {'pinnedPatches': pinned, 'ohosSelected': len(ohos), 'unpinnedOhos': len(unpinned)}))

    built = prefix / 'source-build.json'
    if built.is_file():
        receipt = read_json(built)
        rows.append(item('prefix.version',
                         'ok' if receipt.get('version') == version else 'stale',
                         'the prefix must be the build of this exact source',
                         receipt.get('version')))
        dsh_manifest = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
        if dsh_manifest.is_file():
            engines = read_json(dsh_manifest).get('engines', {}).get('node')
            rows.append(item('prefix.engines', 'info' if engines else 'missing',
                             'the runtime Node build must satisfy this range; pin it in composition.json',
                             engines))
        undici = prefix / 'node_modules/undici/package.json'
        if undici.is_file():
            rows.append(item('prefix.undici', 'info',
                             'runtime/ohos/net/bootstrap.mjs pins an exact Undici version today',
                             read_json(undici).get('version')))
    else:
        rows.append(item('prefix.source-build.json', 'missing',
                         'pass --prefix pointing at a built source prefix', None))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=DEFAULT_REPO)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--version', required=True, help='Target DSH version, for example 0.2.3-alpha.2')
    parser.add_argument('--node-version', required=True, help='Target runtime Node version, for example 26.13.1')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    prefix = args.prefix.resolve(strict=True)
    rows = check(repo, prefix, args.version, args.node_version)
    summary = {}
    for row in rows:
        summary[row['status']] = summary.get(row['status'], 0) + 1
    document = {'schema': 1, 'repo': str(repo), 'prefix': str(prefix),
                'version': args.version, 'nodeVersion': args.node_version,
                'items': rows, 'summary': summary}
    if args.report:
        args.report.write_text(json.dumps(document, indent=2, ensure_ascii=False) + '\n',
                               encoding='utf-8', newline='\n')
    print(json.dumps(summary, sort_keys=True))
    blockers = [row for row in rows if row['status'] in ('stale', 'missing')]
    for row in blockers:
        print('{status}: {input} :: {detail}'.format(**row), file=sys.stderr)
    return 1 if blockers else 0


if __name__ == '__main__':
    sys.exit(main())
