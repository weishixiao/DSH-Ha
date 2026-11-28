#!/usr/bin/env python3
"""list-patch-drift.py walks the target set in order against a real prefix."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPT = REPO / 'runtime/sources/deepseek-harness/patches-alpha2/list-patch-drift.py'


def load():
    spec = importlib.util.spec_from_file_location('list_patch_drift', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PatchDrift(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.drift = load()

    def fixture(self, root, *, second_diff_matches):
        """Two patches over one file: the first rewrites it, the second matches or does not."""
        repo = root / 'repo'
        (repo / 'runtime/lib').mkdir(parents=True)
        (repo / 'runtime/patches').mkdir(parents=True)
        shutil.copyfile(REPO / 'runtime/lib/rtbuild.py', repo / 'runtime/lib/rtbuild.py')
        (repo / 'runtime/patches/series').write_text('first.diff\nsecond.diff\n', encoding='utf-8')
        (repo / 'runtime/patches/pins.json').write_text(json.dumps({
            'schema': 2, 'patches': {},
            'targetSets': {'android': [], 'ohos': ['first.diff', 'second.diff']},
        }), encoding='utf-8')
        (repo / 'runtime/patches/first.diff').write_text(
            '--- a/lib/x.js\n+++ b/lib/x.js\n@@ -1 +1 @@\n-old line\n+first line\n', encoding='utf-8')
        expected = 'first line' if second_diff_matches else 'other line'
        (repo / 'runtime/patches/second.diff').write_text(
            '--- a/lib/x.js\n+++ b/lib/x.js\n@@ -1 +1 @@\n-%s\n+second line\n' % expected, encoding='utf-8')
        prefix = root / 'prefix'
        (prefix / 'lib').mkdir(parents=True)
        (prefix / 'lib/x.js').write_text('old line\n', encoding='utf-8')
        return repo, prefix

    def test_ordered_chain_continues_after_a_matching_patch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, prefix = self.fixture(root, second_diff_matches=True)
            rows = self.drift.walk(self.drift.load_rtbuild(repo), repo, prefix, 'ohos')
            self.assertEqual([row['status'] for row in rows], ['applies', 'applies'])

    def test_blocked_patch_names_the_file_and_leaves_the_tree_alone(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, prefix = self.fixture(root, second_diff_matches=False)
            before = (prefix / 'lib/x.js').read_text(encoding='utf-8')
            rows = self.drift.walk(self.drift.load_rtbuild(repo), repo, prefix, 'ohos')
            self.assertEqual([row['status'] for row in rows], ['applies', 'blocked'])
            self.assertEqual(rows[1]['file'], 'lib/x.js')
            self.assertIn('hunk 1 matches 0 places', rows[1]['reason'])
            self.assertEqual((prefix / 'lib/x.js').read_text(encoding='utf-8'), before)

    def test_cli_reports_summary_and_exit_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, prefix = self.fixture(root, second_diff_matches=False)
            report = root / 'drift.json'
            result = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), '--repo', str(repo),
                                     '--prefix', str(prefix), '--report', str(report)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            document = json.loads(report.read_text(encoding='utf-8'))
            self.assertEqual(document['summary'], {'patches': 2, 'applies': 1, 'blocked': 1})
            self.assertEqual(json.loads(result.stdout), document['summary'])
            self.assertIn('second.diff', result.stderr)


if __name__ == '__main__':
    unittest.main()