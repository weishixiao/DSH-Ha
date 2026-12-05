#!/usr/bin/env python3
"""Focused failure-path tests; python -B test_validate_reviewed_ui.py.
Set REVIEWED_UI_NODE to an absolute Node path to include the real timeout check.
All fixtures live in TemporaryDirectory, never a prepared runtime prefix.
"""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SPEC = importlib.util.spec_from_file_location('reviewed_ui', Path(__file__).with_name('validate-reviewed-ui.py'))
v = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(v)


class ReviewedUiTests(unittest.TestCase):
    def test_exact_counts_reject_skips_missing_and_false_green(self):
        good = {'exitCode': 0, 'counts': dict(tests=6, **{'pass': 6, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 0})}
        self.assertTrue(v.accepted(good, 6))
        for key, value in [('tests', 5), ('pass', 5), ('fail', 1), ('skipped', 1), ('cancelled', 1), ('todo', 1)]:
            bad = {'exitCode': 0, 'counts': {**good['counts'], key: value}}
            self.assertFalse(v.accepted(bad, 6), key)
        self.assertFalse(v.accepted({'exitCode': 1, 'counts': good['counts']}, 6))
        self.assertFalse(v.accepted({'exitCode': None, 'error': 'test timeout'}, 6))

    def test_tap_counts_must_exist_once(self):
        with self.assertRaises(ValueError):
            v.counts('# tests 6\n# pass 6\n')
        text = '\n'.join('# %s %d' % (k, n) for k, n in [('tests', 6), ('pass', 6), ('fail', 0), ('cancelled', 0), ('skipped', 0), ('todo', 0)])
        self.assertEqual(v.counts(text)['tests'], 6)
        with self.assertRaises(ValueError):
            v.counts(text + '\n# tests 6\n')

    def test_relative_paths_rejected(self):
        with self.assertRaises(Exception):
            v.absolute('relative-prefix')

    def test_fingerprint_detects_addition_removal_and_bytes(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            initial = v.fingerprint(p)
            (p / 'file').write_bytes(b'a')
            one = v.fingerprint(p)
            (p / 'file').write_bytes(b'b')
            two = v.fingerprint(p)
            self.assertNotEqual(initial, one)
            self.assertNotEqual(one, two)
            (p / 'file').unlink()
            self.assertEqual(initial, v.fingerprint(p))

    def test_main_reports_bad_candidate_and_timeout_nonzero(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            prefix = p / 'prefix'
            package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True)
            package.write_text(json.dumps({'version': '0.2.3-alpha.2'}))
            node = p / 'node'
            node.write_bytes(b'fixture')
            report = p / 'report.json'
            argv = ['--prefix', str(prefix), '--node', str(node), '--report', str(report), '--work-dir', str(p / 'work')]
            for failure in (SystemExit('bad candidate hunk matches 0 places'), TimeoutError('test timeout')):
                with patch.object(v, 'validate', side_effect=failure), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(v.main(argv), 1)
                document = json.loads(report.read_text())
                self.assertFalse(document['passed'])
                self.assertTrue(document['prefixUnchanged'])
                self.assertEqual(document['prefixBeforeSha256'], document['prefixAfterSha256'])
                self.assertIn(str(failure), document['error'])

    def test_main_rejects_output_inside_prefix(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            node = p / 'node'
            node.touch()
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                v.main(['--prefix', str(p), '--node', str(node), '--report', str(p / 'report'), '--work-dir', str(p / 'work')])

    def test_loader_hook_asserts_interception(self):
        script = v.script_for('loader-entry-lifecycle', Path.cwd(),
                              {'node_modules/@deepseek-ai/cordis-plugin-loader/lib/index.js': 'export const x=1'},
                              Path(__file__).resolve())
        self.assertIn('registerHooks', script)
        self.assertIn('hits!==1', script)

    def test_credentials_baseline_requires_exact_notification_assertion(self):
        title = 'public credential reconcile notifies changed own __proto__ JSON field'
        output = ('not ok 1 - ' + title + '\n  ---\n'
                  '  error: record change notification is independent of successful read/durability\n'
                  "  code: 'ERR_ASSERTION'\n  name: 'AssertionError'\n  operator: 'deepStrictEqual'\n  ...\n")
        run = {'exitCode': 1, 'stdout': output,
               'counts': {'tests': 3, 'pass': 2, 'fail': 1, 'cancelled': 0, 'skipped': 0, 'todo': 0}}
        self.assertTrue(v.baseline_accepted('credentials-record-own-key', run, 3, 1))
        self.assertFalse(v.baseline_accepted('credentials-record-own-key', {**run, 'stderr': 'LOADER_HOOK_MISS 0'}, 3, 1))
        for bad in (output.replace('record change notification is independent of successful read/durability', 'fixture failure'),
                    output.replace('ERR_ASSERTION', 'MODULE_NOT_FOUND'),
                    output.replace('AssertionError', 'TypeError'),
                    output.replace('deepStrictEqual', 'strictEqual'),
                    output.replace('__proto__ JSON field', 'ordinary changed grant'),
                    output + 'not ok 2 - another failure\n'):
            self.assertFalse(v.baseline_accepted('credentials-record-own-key', {**run, 'stdout': bad}, 3, 1))

    def test_credentials_uses_memory_module_hook(self):
        script = v.script_for('credentials-record-own-key', Path.cwd(),
                              {'node_modules/@deepseek-ai/dsh-credentials-local/lib/index.js': 'export const synthetic=1'},
                              Path(__file__).resolve())
        self.assertIn('registerHooks', script)
        self.assertIn('hits!==1', script)
        self.assertIn('dsh-credentials-local', script)
        self.assertNotIn('cordis-plugin-loader/lib/index.js', script)

    def test_execute_overrides_prefix_and_temporary_environment(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as root:
            work = Path(root)
            with patch.dict(os.environ, {'DSH_TEST_PREFIX': 'wrong', 'NODE_OPTIONS': '--bad',
                                         'TMP': 'wrong', 'TEMP': 'wrong', 'TMPDIR': 'wrong'}):
                with patch.object(v.subprocess, 'run', return_value=SimpleNamespace(returncode=1, stdout='', stderr='')) as run:
                    v.execute(work / 'node', '// synthetic', work / 'prefix', work, 1)
                env = run.call_args.kwargs['env']
                self.assertEqual(env['DSH_TEST_PREFIX'], str(work / 'prefix'))
                self.assertNotIn('NODE_OPTIONS', env)
                for key in ('TMP', 'TEMP', 'TMPDIR'):
                    self.assertEqual(env[key], str(work / 'synthetic-test-storage'))

    @unittest.skipUnless(os.environ.get('REVIEWED_UI_NODE'), 'REVIEWED_UI_NODE required for real subprocess timeout')
    def test_actual_node_timeout(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            result = v.execute(Path(os.environ['REVIEWED_UI_NODE']), 'setInterval(()=>{},1000);', p, p, 0.1)
            self.assertEqual(result.get('error'), 'test timeout')
            self.assertFalse(v.accepted(result, 6))


if __name__ == '__main__':
    unittest.main(verbosity=2)
