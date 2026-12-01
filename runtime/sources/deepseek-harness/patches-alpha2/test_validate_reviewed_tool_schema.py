#!/usr/bin/env python3
"""Pure schema validator tests; no shared/runtime prefix is read or executed."""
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
spec = importlib.util.spec_from_file_location('reviewed_schema', Path(__file__).with_name('validate-reviewed-tool-schema.py'))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


class ReviewedSchemaTests(unittest.TestCase):
    def result(self, expected=0):
        return {'exitCode': 0, 'moduleHookHits': {'index': 1, 'checker': 1},
                'counts': {'tests': 1, 'pass': 1, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 0},
                'measurement': {'entriesCalls': expected, 'diagnostic': v.DIAGNOSTIC}}

    def test_exact_counts_hooks_and_real_counter_delta(self):
        self.assertTrue(v.accepted(self.result(1), 1))
        self.assertTrue(v.accepted(self.result(0), 0))
        self.assertFalse(v.accepted(self.result(1), 0))
        self.assertFalse(v.accepted(self.result(0), 1))
        for key in ('tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'):
            run = self.result(); run['counts'][key] += 1
            self.assertFalse(v.accepted(run, 0))
        for hooks in [{}, {'index': 1, 'checker': 0}, {'index': 0, 'checker': 1}, {'index': 1, 'checker': 2}]:
            self.assertFalse(v.accepted({**self.result(), 'moduleHookHits': hooks}, 0))
        self.assertFalse(v.accepted({**self.result(), 'measurement': {'entriesCalls': 0, 'diagnostic': 'approximate'}}, 0))
        self.assertFalse(v.accepted({**self.result(), 'exitCode': 1}, 0))

    def test_candidate_preserves_original_two_hunks_and_only_renames_headers(self):
        original = v.REPO / 'runtime/patches' / v.ORIGINAL
        raw = original.read_bytes()
        with tempfile.TemporaryDirectory() as root:
            candidate = Path(root) / 'candidate.diff'
            renamed = raw.replace(v.OLD_CHECKER.encode(), v.CHECKER.encode())
            candidate.write_bytes(renamed)
            v.check_candidate(candidate, original)
            self.assertEqual(raw.splitlines()[2:], renamed.splitlines()[2:])
            for bad in [renamed.replace(b'KEYWORD_TYPES', b'KEYWORD_OTHER', 1), raw, renamed + b'\n']:
                candidate.write_bytes(bad)
                with self.assertRaises(ValueError):
                    v.check_candidate(candidate, original)

    def test_public_index_and_checker_both_in_full_overlay(self):
        script = v.script_for(Path.cwd(), {v.INDEX: 'export const publicIndex=1;',
            v.CHECKER: 'export const checker=1;', 'node_modules/dependency.js': 'export const predecessor=1;'}, 1)
        for value in ['publicIndex=1', 'checker=1', 'predecessor=1', 'REVIEWED_SCHEMA_INDEX', 'hits.index!==1', 'hits.checker!==1']:
            self.assertIn(value, script)
        fixture = (v.HERE / v.FIXTURE).read_text(encoding='utf-8')
        self.assertEqual(fixture.count("test('"), 1)
        self.assertLess(fixture.index('await import(moduleUrl)'), fixture.index("t.mock.method(Object, 'entries')"))
        self.assertIn('error.violations.includes', fixture)

    def test_tap_and_measurement_evidence_required_once(self):
        text = '\n'.join('# %s %s' % item for item in self.result()['counts'].items())
        evidence = {'moduleHookHits': {'index': 1, 'checker': 1}}
        measure = self.result()['measurement']
        output = text + '\n# REVIEWED_SCHEMA_HOOK ' + json.dumps(evidence) + '\n# # REVIEWED_SCHEMA_MEASURE ' + json.dumps(measure) + '\n'
        for good, expected in [(output, True), (text, False), (output + '# REVIEWED_SCHEMA_HOOK {}\n', False)]:
            run = v.subprocess.CompletedProcess(['node'], 0, good, '')
            with patch.object(v.subprocess, 'run', return_value=run):
                result = v.execute(Path('/node'), '', Path.cwd(), 1)
            self.assertEqual(v.accepted(result, 0), expected)

    def test_environment_strips_prefix_credentials_and_node_injection(self):
        with patch.dict(os.environ, {'PATH': 'fixture', 'NODE_OPTIONS': 'evil', 'DSH_PREFIX': 'evil', 'API_KEY': 'fixture'}, clear=True):
            self.assertEqual(v.environment(), {'PATH': 'fixture'})

    def test_fingerprint_detects_name_add_remove_and_bytes(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root); empty = v.fingerprint(p)
            (p / 'x').write_bytes(b'a'); one = v.fingerprint(p)
            (p / 'x').write_bytes(b'b'); self.assertNotEqual(one, v.fingerprint(p))
            (p / 'x').unlink(); self.assertEqual(empty, v.fingerprint(p))

    def test_timeout_and_absolute_output_isolation(self):
        with patch.object(v.subprocess, 'run', side_effect=v.subprocess.TimeoutExpired(['node'], 1)):
            self.assertFalse(v.accepted(v.execute(Path('/node'), '', Path.cwd(), 1), 0))
        with self.assertRaises(Exception):
            v.absolute('relative')
        with tempfile.TemporaryDirectory() as root:
            p = Path(root); node = p / 'node'; node.touch()
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                v.main(['--prefix', str(p), '--node', str(node), '--report', str(p / 'out'), '--work-dir', str(p / 'work')])

    def test_main_preserves_hashes_and_fails_on_hunk_error(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root); prefix = p / 'prefix'
            package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True); package.write_text(json.dumps({'version': '0.2.3-alpha.2'}))
            node = p / 'node'; node.touch(); report = p / 'report.json'
            with patch.object(v, 'inputs', return_value={'fixture': 'hash'}), \
                 patch.object(v, 'validate', side_effect=SystemExit('bad original hunk')), contextlib.redirect_stdout(io.StringIO()):
                code = v.main(['--prefix', str(prefix), '--node', str(node), '--report', str(report), '--work-dir', str(p / 'work')])
            doc = json.loads(report.read_text())
            self.assertEqual(code, 1); self.assertTrue(doc['prefixUnchanged']); self.assertTrue(doc['inputsUnchanged'])
            self.assertIn('bad original hunk', doc['error'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
