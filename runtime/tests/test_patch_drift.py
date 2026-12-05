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

    def test_ports_stop_before_target_and_do_not_apply_later_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, prefix = self.fixture(root, second_diff_matches=True)
            candidate = root / 'candidate.diff'
            candidate.write_text((repo / 'runtime/patches/first.diff').read_text(encoding='utf-8'), encoding='utf-8')
            overlay = {}
            rows = self.drift.walk(self.drift.load_rtbuild(repo), repo, prefix, 'ohos',
                                   ports={'first.diff': candidate}, stop_before='second.diff',
                                   strict_ports=True, overlay_out=overlay)
            self.assertEqual([row['patch'] for row in rows], ['first.diff'])
            self.assertEqual(overlay['lib/x.js'], 'first line\n')
            self.assertEqual((prefix / 'lib/x.js').read_text(), 'old line\n')

    def test_registered_port_failure_is_not_silently_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            repo, prefix = self.fixture(Path(directory), second_diff_matches=False)
            with self.assertRaisesRegex(ValueError, 'Registered port failed: second.diff'):
                self.drift.walk(self.drift.load_rtbuild(repo), repo, prefix, 'ohos',
                                ports={'second.diff': repo / 'runtime/patches/second.diff'}, strict_ports=True)

    def test_port_map_rejects_duplicate_unknown_and_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, _ = self.fixture(root, second_diff_matches=True)
            port_map = root / 'ports.txt'
            (root / 'candidate.diff').write_text('candidate', encoding='utf-8')
            for value in ('first.diff=candidate.diff\nfirst.diff=candidate.diff\n',
                          'unknown.diff=candidate.diff\n', 'first.diff=../candidate.diff\n'):
                port_map.write_text(value, encoding='utf-8')
                with self.assertRaises(ValueError):
                    self.drift.load_ports(port_map, repo)
            port_map.write_text('first.diff=candidate.diff\n', encoding='utf-8')
            self.assertEqual(self.drift.load_ports(port_map, repo), {'first.diff': root / 'candidate.diff'})

    def test_repeated_file_headers_do_not_silently_discard_earlier_hunks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, prefix = self.fixture(root, second_diff_matches=True)
            candidate = root / 'repeated.diff'
            candidate.write_text(
                '--- a/lib/x.js\n+++ b/lib/x.js\n@@ -1 +1 @@\n-old line\n+first line\n'
                '--- a/lib/x.js\n+++ b/lib/x.js\n@@ -1 +1 @@\n-first line\n+second line\n',
                encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Repeated file headers'):
                self.drift.walk(self.drift.load_rtbuild(repo), repo, prefix, 'ohos',
                                ports={'first.diff': candidate})
            self.assertEqual((prefix / 'lib/x.js').read_text(), 'old line\n')

    def test_overcounted_hunk_cannot_swallow_the_next_file_header(self):
        malformed = (
            '--- a/lib/x.js\n+++ b/lib/x.js\n@@ -1,2 +1,3 @@\n'
            ' unchanged\n+added\n'
            '--- a/lib/y.js\n+++ b/lib/y.js\n@@ -1 +1 @@\n-old\n+new\n')
        with self.assertRaisesRegex(ValueError, 'cross the next file header'):
            self.drift.load_rtbuild(REPO).parse_unified_diff(malformed)

    def test_valid_multifile_diff_preserves_each_target(self):
        text = (
            '--- a/lib/x.js\n+++ b/lib/x.js\n@@ -1 +1,2 @@\n'
            ' unchanged\n+added\n'
            '--- a/lib/y.js\n+++ b/lib/y.js\n@@ -1 +1 @@\n-old\n+new\n')
        parsed = self.drift.load_rtbuild(REPO).parse_unified_diff(text)
        self.assertEqual([path for path, _ in parsed], ['lib/x.js', 'lib/y.js'])
        self.assertEqual(parsed[1][1], [('old\n', 'new\n')])

    def test_unknown_stop_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            repo, prefix = self.fixture(Path(directory), second_diff_matches=True)
            with self.assertRaisesRegex(ValueError, 'Stop patch is not selected'):
                self.drift.walk(self.drift.load_rtbuild(repo), repo, prefix, 'ohos', stop_before='typo.diff')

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