#!/usr/bin/env python3
"""Pure LiveShare acceptance-runner tests; no runtime prefix execution."""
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
spec = importlib.util.spec_from_file_location('reviewed_liveshare', Path(__file__).with_name('validate-reviewed-liveshare.py'))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


class ReviewedLiveShareTests(unittest.TestCase):
    def result(self, failures=0):
        return {'exitCode': int(failures > 0), 'moduleHookHits': 1,
                'counts': {'tests': 4, 'pass': 4 - failures, 'fail': failures,
                           'cancelled': 0, 'skipped': 0, 'todo': 0}}

    def test_fixed_exact_counts_and_zero_skips(self):
        self.assertTrue(v.accepted(self.result()))
        for key in ('tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'):
            run = self.result(); run['counts'][key] += 1
            self.assertFalse(v.accepted(run))
        for key, value in [('exitCode', 1), ('moduleHookHits', 0), ('error', 'hook missing')]:
            self.assertFalse(v.accepted({**self.result(), key: value}))

    def test_baseline_is_complete_observation_not_invented_failure_count(self):
        for failures in range(5):
            self.assertTrue(v.baseline_observed(self.result(failures)))
        for key in ('cancelled', 'skipped', 'todo'):
            run = self.result(2); run['counts'][key] = 1
            self.assertFalse(v.baseline_observed(run))
        self.assertFalse(v.baseline_observed({'exitCode': None, 'error': 'timeout'}))
        self.assertFalse(v.baseline_observed({**self.result(2), 'moduleHookHits': 0}))

    def test_original_fixture_remains_four_real_public_synthetic_cases(self):
        source = v.FIXTURE.read_text(encoding='utf-8')
        self.assertEqual(source.count("test('"), 4)
        for call in ['api.testRelay()', 'api.identity({})', 'api.testPublish(', 'api.create(', 'api.list()']:
            self.assertIn(call, source)
        self.assertIn('fixture-owner', source)
        self.assertIn('cleanupErrors', source)

    def test_script_preserves_all_predecessors_and_isolates_temp_environment(self):
        script = v.script_for(Path.cwd(), {v.TARGET: 'export const target=1;',
                   'node_modules/dependency.js': 'export const predecessor=1;'}, Path.cwd())
        for text in ['target=1', 'predecessor=1', 'OHOS_TEST_DSH_PREFIX', 'TEMP', 'TMP', 'TMPDIR', 'hits!==1']:
            self.assertIn(text, script)
        with patch.dict(os.environ, {'PATH': 'fixture', 'API_KEY': 'fixture', 'NODE_OPTIONS': 'evil', 'DSH_TEST_PREFIX': 'evil'}, clear=True):
            self.assertEqual(v.environment(), {'PATH': 'fixture'})

    def test_tap_missing_duplicate_or_hookless_output_fails(self):
        text = '\n'.join('# %s %s' % item for item in self.result()['counts'].items())
        self.assertEqual(v.counts(text), self.result()['counts'])
        for output in ['', text + '\n# tests 4']:
            with self.assertRaises(ValueError): v.counts(output)
        run = v.subprocess.CompletedProcess(['node'], 0, text, '')
        with patch.object(v.subprocess, 'run', return_value=run):
            self.assertIn('error', v.execute(Path('/node'), '', Path.cwd(), 1))

    def test_fingerprint_and_output_isolation(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root); initial = v.fingerprint(p)
            (p / 'file').write_bytes(b'one'); one = v.fingerprint(p)
            (p / 'file').write_bytes(b'two'); self.assertNotEqual(one, v.fingerprint(p))
            (p / 'file').unlink(); self.assertEqual(initial, v.fingerprint(p))
            node = p / 'node'; node.touch()
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                v.main(['--prefix', str(p), '--node', str(node), '--report', str(p / 'out'), '--work-dir', str(p / 'work')])
        with self.assertRaises(Exception): v.absolute('relative')

    def test_main_hunk_failure_has_prefix_and_input_hashes(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root); prefix = p / 'prefix'; package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True); package.write_text(json.dumps({'version': '0.2.3-alpha.2'}))
            node = p / 'node'; node.touch(); report = p / 'report.json'
            with patch.object(v, 'inputs', return_value={'fixture': 'hash'}), \
                 patch.object(v, 'validate', side_effect=SystemExit('candidate does not apply')), contextlib.redirect_stdout(io.StringIO()):
                code = v.main(['--prefix', str(prefix), '--node', str(node), '--report', str(report), '--work-dir', str(p / 'work')])
            doc = json.loads(report.read_text())
            self.assertEqual(code, 1); self.assertTrue(doc['prefixUnchanged']); self.assertTrue(doc['inputsUnchanged'])
            self.assertIn('candidate does not apply', doc['error'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
