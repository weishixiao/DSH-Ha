#!/usr/bin/env python3
"""check-ios-seams.py reports stale iOS specialization anchors without editing anything."""
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPT = REPO / 'runtime/sources/deepseek-harness/patches-alpha2/check-ios-seams.py'


def load():
    spec = importlib.util.spec_from_file_location('check_ios_seams', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def anchor_map(specialization):
    """Every anchor grouped by file: one file can carry several scopes."""
    files = {}
    for target, pairs in specialization.DIAGNOSTIC_EDITS.items():
        files.setdefault(target, []).extend(before for before, _ in pairs)
    files.setdefault(specialization.ATTACHMENTS, []).extend(
        before for before, _ in specialization.ATTACHMENT_EDITS)
    for target, pairs in specialization.ACTIVITY_EDITS.items():
        files.setdefault(target, []).extend(before for before, _ in pairs)
    files.setdefault(specialization.PRELOAD, []).append(specialization.PRELOAD_BEFORE)
    return files


class IosSeams(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = load()
        cls.specialization = cls.check.load_specialization(REPO)

    def write_tree(self, root, files):
        for relative, anchors in files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('\n'.join(anchors) + '\n', encoding='utf-8')

    def test_every_anchor_reports_exactly_once_for_a_matching_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            tree = Path(directory)
            self.write_tree(tree, anchor_map(self.specialization))
            rows = self.check.collect(tree, REPO)
            self.assertEqual(self.check.summarize(rows), {'ok': len(rows)})

    def test_missing_target_and_stale_anchor_are_distinguished(self):
        with tempfile.TemporaryDirectory() as directory:
            tree = Path(directory)
            target = next(iter(self.specialization.DIAGNOSTIC_EDITS))
            (tree / target).parent.mkdir(parents=True, exist_ok=True)
            (tree / target).write_text('different text\n', encoding='utf-8')
            statuses = {row['status'] for row in self.check.collect(tree, REPO)}
            self.assertIn('stale-anchor', statuses)
            self.assertIn('missing-target', statuses)

    def test_duplicated_anchor_is_ambiguous_not_ok(self):
        with tempfile.TemporaryDirectory() as directory:
            tree = Path(directory)
            files = anchor_map(self.specialization)
            first = next(iter(files))
            files[first] = files[first] + files[first]
            self.write_tree(tree, files)
            rows = self.check.collect(tree, REPO)
            self.assertIn('ambiguous-anchor', {row['status'] for row in rows})

    def test_cli_exits_nonzero_and_reports_json_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            tree = Path(directory)
            report = Path(directory) / 'seams.json'
            result = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), '--tree', str(tree),
                                     '--repo', str(REPO), '--report', str(report)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            document = json.loads(report.read_text(encoding='utf-8'))
            self.assertEqual(json.loads(result.stdout), document['summary'])
            self.assertEqual(sum(document['summary'].values()), len(document['rows']))
            # A bare tree has no composed runtime/* either, so absent targets are real here.
            self.assertGreater(document['summary'].get('missing-target', 0), 0)


if __name__ == '__main__':
    unittest.main()
