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


def load_ports(path, repo):
    """Read explicit original=candidate basenames; never guess z-prefixes."""
    order = set(load_rtbuild(repo).patch_names(str(repo / 'runtime/patches')))
    ports = {}
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.count('=') != 1:
            raise ValueError('Invalid port map line %d' % number)
        name, candidate = (part.strip() for part in line.split('=', 1))
        if name not in order or name in ports:
            raise ValueError('Unknown or duplicate port: ' + name)
        if (not candidate.endswith('.diff') or '/' in candidate or '\\' in candidate
                or candidate in ('.', '..') or ':' in candidate):
            raise ValueError('Port must name a candidate basename: ' + candidate)
        source = (path.parent / candidate).resolve(strict=True)
        if source.parent != path.parent.resolve():
            raise ValueError('Candidate escapes port map directory')
        ports[name] = source
    return ports


def walk(rtbuild, repo, prefix, target, *, ports=None, stop_before=None,
         strict_ports=False, overlay_out=None):
    pins = json.loads((repo / 'runtime/patches/pins.json').read_text(encoding='utf-8'))
    names, _ = rtbuild.select_dsh_patches(pins, str(repo / 'runtime/patches'), target)
    ports = ports or {}
    if stop_before is not None and stop_before not in names:
        raise ValueError('Stop patch is not selected for target: ' + stop_before)
    overlay = {}
    rows = []
    for name in names:
        if name == stop_before:
            break
        source = ports.get(name, repo / 'runtime/patches' / name)
        text = source.read_text(encoding='utf-8')
        parsed = rtbuild.parse_unified_diff(text)
        paths = [relative for relative, _ in parsed]
        if len(paths) != len(set(paths)):
            raise ValueError('Repeated file headers in patch; merge hunks under one header: ' + name)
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
            if strict_ports and name in ports:
                raise ValueError('Registered port failed: %s :: %s' % (name, problem['reason']))
            rows.append({'patch': name, 'status': 'blocked', **problem})
    if overlay_out is not None:
        overlay_out.update(overlay)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--repo', type=Path, default=DEFAULT_REPO)
    parser.add_argument('--target', default='ohos', choices=['android', 'ohos'])
    parser.add_argument('--report', type=Path)
    parser.add_argument('--port-map', type=Path, help='Explicit candidate substitution map; does not change pins')
    parser.add_argument('--stop-before', help='Return the state immediately before this selected patch')
    parser.add_argument('--strict-ports', action='store_true', help='Fail immediately if a registered candidate fails')
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    prefix = args.prefix.resolve(strict=True)
    ports = load_ports(args.port_map.resolve(strict=True), repo) if args.port_map else {}
    rows = walk(load_rtbuild(repo), repo, prefix, args.target, ports=ports,
                stop_before=args.stop_before, strict_ports=args.strict_ports)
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