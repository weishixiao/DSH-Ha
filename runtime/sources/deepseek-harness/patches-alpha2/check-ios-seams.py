#!/usr/bin/env python3
"""Check the iOS specialization seams against a concrete runtime tree.

`tooling/ios/specialize-runtime.py` rewrites exact anchors in the composed
runtime. Every anchor must exist exactly once, or the specialization aborts
half way through. This script answers the question that blocks an alpha.2 iOS
composition: which of those anchors no longer exist in the tree we intend to
specialize, and which target files are missing entirely.

It is read-only. It never edits the tree and never changes default pins.

Run it on the OH-expanded composition immediately before specialization. Against
a bare source prefix the `node_modules` anchors still reflect the pre-patch
state, because the OH patch series is what introduces the HarmonyOS-specific
text those edits rewrite; the report is then a migration checklist, not a
verdict that the source is broken.

Exit status: 0 when every checked anchor matched exactly once, 1 otherwise.
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_REPO = HERE.parents[3]


def load_specialization(repo):
    path = repo / 'tooling/ios/specialize-runtime.py'
    spec = importlib.util.spec_from_file_location('ios_specialization', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def resolve(tree, repo, relative):
    """Compose output keeps runtime/* inside the tree; a bare source prefix does not."""
    direct = tree / relative
    if direct.is_file():
        return direct, 'tree'
    fallback = repo / relative
    if relative.startswith('runtime/') and fallback.is_file():
        return fallback, 'repo'
    return None, 'absent'


def check_anchors(tree, repo, target, pairs, label, rows):
    path, origin = resolve(tree, repo, target)
    if path is None:
        rows.append({'scope': label, 'file': target, 'origin': 'absent', 'anchor': None,
                     'count': None, 'status': 'missing-target'})
        return
    text = path.read_text(encoding='utf-8', errors='surrogateescape')
    for before, _after in pairs:
        count = text.count(before)
        rows.append({'scope': label, 'file': target, 'origin': origin,
                     'anchor': before[:60], 'count': count,
                     'status': 'ok' if count == 1 else ('stale-anchor' if count == 0 else 'ambiguous-anchor')})


def collect(tree, repo):
    specialization = load_specialization(repo)
    rows = []
    for target, pairs in specialization.DIAGNOSTIC_EDITS.items():
        check_anchors(tree, repo, target, pairs, 'diagnostic', rows)
    check_anchors(tree, repo, specialization.ATTACHMENTS, specialization.ATTACHMENT_EDITS, 'attachment', rows)
    for target, pairs in specialization.ACTIVITY_EDITS.items():
        check_anchors(tree, repo, target, pairs, 'activity', rows)
    check_anchors(tree, repo, specialization.PRELOAD,
                  ((specialization.PRELOAD_BEFORE, specialization.PRELOAD_AFTER),), 'preload', rows)
    return rows


def summarize(rows):
    summary = {}
    for row in rows:
        summary[row['status']] = summary.get(row['status'], 0) + 1
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tree', type=Path, required=True, help='Composed runtime tree or built source prefix')
    parser.add_argument('--repo', type=Path, default=DEFAULT_REPO)
    parser.add_argument('--report', type=Path, help='Write the JSON report here instead of stdout only')
    args = parser.parse_args()
    tree = args.tree.resolve(strict=True)
    repo = args.repo.resolve(strict=True)
    rows = collect(tree, repo)
    summary = summarize(rows)
    report = {'schema': 1, 'tree': str(tree), 'repo': str(repo), 'rows': rows, 'summary': summary}
    if args.report:
        args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n',
                               encoding='utf-8', newline='\n')
    print(json.dumps(summary, sort_keys=True))
    blocked = sum(summary.get(name, 0) for name in ('missing-target', 'stale-anchor', 'ambiguous-anchor'))
    if blocked:
        for row in rows:
            if row['status'] != 'ok':
                print('{status}: {scope} {file} :: {anchor}'.format(**row), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
