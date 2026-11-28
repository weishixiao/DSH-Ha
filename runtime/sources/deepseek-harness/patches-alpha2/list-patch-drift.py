#!/usr/bin/env python3
"""List, in series order, which patches still match the tree we want to compose.

`engine_source.py assess` answers "does this patch apply to the pristine tree" one
patch at a time. The composition applies them in series, so the useful question is
"where does the ordered chain first stop, and why, for every patch". This walks the
target set in order, keeps the already-applied result in memory, and reports each
patch's first mismatching hunk without writing anything.

Read-only: the prefix is never modified.

Exit status: 0 when every selected patch applies, 1 otherwise.
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_REPO = HERE.parents[3]


def load_rtbuild(repo):
    path = repo / 'runtime/lib/rtbuild.py'
    spec = importlib.util.spec_from_file_location('patch_rtbuild', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def walk(rtbuild, repo, prefix, target):
    pins = json.loads((repo / 'runtime/patches/pins.json').read_text(encoding='utf-8'))
    names, _ = rtbuild.select_dsh_patches(pins, str(repo / 'runtime/patches'), target)
    overlay = {}
    rows = []
    for name in names:
        text = (repo / 'runtime/patches' / name).read_text(encoding='utf-8')
        parsed = rtbuild.parse_unified_diff(text)
        staged = {}
        problem = None
        for relative, hunks in parsed:
            if relative in overlay:
                raw = overlay[relative]
            else:
                path = prefix / relative
                if not path.is_file():
                    problem = {'file': relative, 'reason': 'target file is absent from the tree'}
                    break
                raw = path.read_text(encoding='utf-8', errors='surrogateescape')
            try:
                staged[relative] = rtbuild.apply_hunks(raw, hunks, '%s %s' % (name, relative))
            except SystemExit as error:
                problem = {'file': relative, 'reason': str(error)}
                break
        if problem is None:
            overlay.update(staged)
            rows.append({'patch': name, 'status': 'applies'})
        else:
            rows.append({'patch': name, 'status': 'blocked', **problem})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--repo', type=Path, default=DEFAULT_REPO)
    parser.add_argument('--target', default='ohos', choices=['android', 'ohos'])
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    prefix = args.prefix.resolve(strict=True)
    rows = walk(load_rtbuild(repo), repo, prefix, args.target)
    blocked = [row for row in rows if row['status'] == 'blocked']
    document = {'schema': 1, 'prefix': str(prefix), 'target': args.target,
                'patches': rows,
                'summary': {'patches': len(rows), 'applies': len(rows) - len(blocked),
                            'blocked': len(blocked)}}
    if args.report:
        args.report.write_text(json.dumps(document, indent=2, ensure_ascii=False) + '\n',
                               encoding='utf-8', newline='\n')
    print(json.dumps(document['summary'], sort_keys=True))
    for row in blocked[:20]:
        print('{patch} :: {file} :: {reason}'.format(**row), file=sys.stderr)
    return 1 if blocked else 0


if __name__ == '__main__':
    sys.exit(main())