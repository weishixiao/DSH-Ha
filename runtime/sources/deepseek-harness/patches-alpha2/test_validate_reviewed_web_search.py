#!/usr/bin/env python3
"""Logic tests only; never reads a runtime prefix or launches credential APIs."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('reviewed_search', Path(__file__).with_name('validate-reviewed-web-search.py'))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
common = v.load_common()


def failure(number, title, message):
    return ('not ok %d - %s\n  ---\n  error: %s\n' % (number, title, message)
            + "  code: 'ERR_ASSERTION'\n  name: 'AssertionError'\n  operator: 'strictEqual'\n  ...\n")


class WebSearchValidatorTests(unittest.TestCase):
    def baseline(self):
        return {'exitCode': 1,
                'counts': {'tests': 6, 'pass': 4, 'fail': 2, 'cancelled': 0, 'skipped': 0, 'todo': 0},
                'stdout': failure(1, v.FIRST, 'the staged draft text is retained')
                          + failure(6, v.SIXTH, 'a refused write must not read the credential back')}

    def test_exact_baseline_failures_and_target_assertions(self):
        run = self.baseline()
        self.assertTrue(v.baseline_accepted(common, run))
        for output in [run['stdout'].replace('the staged draft text is retained', 'fixture error'),
                       run['stdout'].replace('a refused write must not read the credential back', 'other assertion'),
                       run['stdout'].replace('ERR_ASSERTION', 'MODULE_NOT_FOUND'),
                       run['stdout'].replace('AssertionError', 'TypeError'),
                       run['stdout'].replace('strictEqual', 'deepStrictEqual'),
                       run['stdout'].replace('not ok 6', 'not ok 5')]:
            self.assertFalse(v.baseline_accepted(common, {**run, 'stdout': output}))
        self.assertFalse(v.baseline_accepted(common, {**run, 'stderr': 'LOADER_HOOK_MISS 0'}))
        for marker in ('unhandledRejection', 'uncaughtException', 'asynchronous activity'):
            self.assertFalse(v.baseline_accepted(common, {**run, 'stderr': marker}))

    def test_all_provider_replies_have_arrays_and_cleanup_drains(self):
        source = v.TEST.read_text(encoding='utf-8')
        self.assertNotIn('listProviders() { return { ok: true, value: {} }', source)
        self.assertEqual(source.count("value: { search: [{ id: 'deepseek-official' }], fetch: [{ id: 'http' }] }"), 2)
        self.assertEqual(source.count('t.after(async () => { card.dispose(); await settle(); });'), 2)
        case6 = source[source.index("test('a refused key write never reads"):]
        self.assertLess(case6.index('await settle();'), case6.index('const before = calls.length;'))
        self.assertIn("assert.deepEqual(writes, [[REF, DRAFT]])", case6)
        self.assertIn('assert.equal(calls.length, before', case6)

    def test_fixed_six_with_zero_skips_required(self):
        run = {'exitCode': 0, 'counts': {'tests': 6, 'pass': 6, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 0}}
        self.assertTrue(common.accepted(run, 6))
        for key in ('fail', 'cancelled', 'skipped', 'todo'):
            self.assertFalse(common.accepted({**run, 'counts': {**run['counts'], key: 1}}, 6))
        self.assertFalse(common.accepted({'exitCode': None, 'error': 'test timeout'}, 6))

    def test_fixture_injection_requires_exact_read_anchors(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'test.mjs'
            path.write_text("const page=readFileSync(pagePath, 'utf8'); const front=readFileSync(frontendPath, 'utf8');", encoding='utf-8')
            script = v.script_for(path, 'page source', 'frontend source')
            self.assertIn(json.dumps('page source'), script)
            self.assertNotIn('readFileSync(', script)
            path.write_text('no anchors', encoding='utf-8')
            with self.assertRaises(ValueError):
                v.script_for(path, '', '')

    def test_fixture_keeps_all_six_contracts_and_shipped_algorithm(self):
        source = v.TEST.read_text(encoding='utf-8')
        self.assertEqual(source.count("test('"), 6)
        for anchor in ['new RealController(', "fblock('var iI=class')", "fblock('function ff(')",
                       'let hostHasKey = configured', 'writeReplies.shift()', 'await actions.save()',
                       "edit('legacyApiKey', text)", 'the staged draft text is retained',
                       'the acknowledged save clears draft text', 'fixture local read assembly fault',
                       'readback: () => described(false)', 'a refused write must not read the credential back']:
            self.assertIn(anchor, source)
        self.assertNotIn('const api = { apply(ctx)', source)
        self.assertNotIn('async writeKey(', source)
        self.assertNotIn('async save(){', source)

    def test_main_bad_hunk_and_timeout_report_nonzero(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            prefix = p / 'prefix'
            package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True)
            package.write_text(json.dumps({'version': '0.2.3-alpha.2'}))
            node = p / 'node'
            node.touch()
            report = p / 'report.json'
            argv = ['--prefix', str(prefix), '--node', str(node), '--report', str(report), '--work-dir', str(p / 'work')]
            for error in (SystemExit('candidate hunk matches 0 places'), TimeoutError('test timeout')):
                with patch.object(v, 'validate', side_effect=error), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(v.main(argv), 1)
                result = json.loads(report.read_text())
                self.assertTrue(result['prefixUnchanged'])
                self.assertFalse(result['passed'])
                self.assertEqual(result['prefixBeforeSha256'], result['prefixAfterSha256'])
                self.assertIn(str(error), result['error'])

    def test_output_inside_prefix_and_relative_path_rejected(self):
        with self.assertRaises(Exception):
            common.absolute('relative')
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            node = p / 'node'
            node.touch()
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                v.main(['--prefix', str(p), '--node', str(node), '--report', str(p / 'report'), '--work-dir', str(p / 'work')])


if __name__ == '__main__':
    unittest.main(verbosity=2)
