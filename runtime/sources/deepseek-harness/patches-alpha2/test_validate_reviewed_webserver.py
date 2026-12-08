#!/usr/bin/env python3
"""Pure validator/failure-path tests; no runtime prefix is read or executed."""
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
spec = importlib.util.spec_from_file_location('reviewed_webserver', Path(__file__).with_name('validate-reviewed-webserver.py'))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


class ReviewedWebserverTests(unittest.TestCase):
    def result(self, baseline=False):
        return {'exitCode': int(baseline), 'moduleHookHits': 1,
                'counts': {'tests': 4, 'pass': 3 if baseline else 4, 'fail': int(baseline),
                           'cancelled': 0, 'skipped': 0, 'todo': 0},
                'failedTests': ['serveResource entry skips independently aborted request/response/signal'] if baseline else []}

    def test_fixed_and_baseline_exact_counts_and_failure_identity(self):
        self.assertTrue(v.accepted(self.result()))
        self.assertTrue(v.accepted(self.result(True), True))
        for key in ('tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'):
            run = self.result()
            run['counts'][key] += 1
            self.assertFalse(v.accepted(run))
        for key, value in [('exitCode', 1), ('moduleHookHits', 0), ('error', 'missing evidence')]:
            self.assertFalse(v.accepted({**self.result(), key: value}))
        self.assertFalse(v.accepted({**self.result(True), 'failedTests': ['unrelated HTTP failure']}, True))

    def test_tap_requires_each_summary_once(self):
        text = '\n'.join('# %s %s' % item for item in self.result()['counts'].items())
        self.assertEqual(v.counts(text), self.result()['counts'])
        for bad in ['', text + '\n# tests 4', '# tests 4']:
            with self.assertRaises(ValueError):
                v.counts(bad)

    def test_environment_has_no_prefix_credentials_or_node_injection(self):
        with patch.dict(os.environ, {'PATH': 'fixture', 'NODE_OPTIONS': 'evil', 'DSH_PREFIX': 'evil', 'API_KEY': 'fixture'}, clear=True):
            self.assertEqual(v.environment(), {'PATH': 'fixture'})

    def test_overlay_keeps_dependency_and_target_and_observes_hook(self):
        script = v.script_for(Path.cwd(), {v.TARGET: 'export const target=1;',
                    'node_modules/@deepseek-ai/cordis/lib/index.js': 'export const dependency=1;'}, Path.cwd())
        self.assertIn('target=1', script)
        self.assertIn('dependency=1', script)
        self.assertIn('hits!==1', script)
        self.assertIn('REVIEWED_WEBSERVER_WORK', script)

    def test_fingerprint_detects_name_add_remove_and_bytes(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            empty = v.fingerprint(p)
            (p / 'x').write_bytes(b'a')
            one = v.fingerprint(p)
            (p / 'x').write_bytes(b'b')
            self.assertNotEqual(one, v.fingerprint(p))
            (p / 'x').unlink()
            self.assertEqual(empty, v.fingerprint(p))

    def test_timeout_and_missing_hook_are_failures(self):
        with patch.object(v.subprocess, 'run', side_effect=v.subprocess.TimeoutExpired(['node'], 1)):
            self.assertFalse(v.accepted(v.execute(Path('/node'), '', Path.cwd(), 1)))
        output = '\n'.join('# %s %s' % item for item in self.result()['counts'].items())
        run = v.subprocess.CompletedProcess(['node'], 0, output, '')
        with patch.object(v.subprocess, 'run', return_value=run):
            self.assertIn('error', v.execute(Path('/node'), '', Path.cwd(), 1))

    def test_outputs_must_be_outside_prefix_and_absolute(self):
        with self.assertRaises(Exception):
            v.absolute('relative')
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            node = p / 'node'; node.touch()
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                v.main(['--prefix', str(p), '--node', str(node), '--report', str(p / 'out'), '--work-dir', str(p / 'work')])

    def test_main_candidate_failure_reports_hashes_and_nonzero(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root); prefix = p / 'prefix'
            package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True); package.write_text(json.dumps({'version': '0.2.3-alpha.2'}))
            node = p / 'node'; node.touch(); report = p / 'report.json'
            with patch.object(v, 'inputs', return_value={'fixture': 'hash'}), \
                 patch.object(v, 'validate', side_effect=SystemExit('bad candidate hunk')), contextlib.redirect_stdout(io.StringIO()):
                code = v.main(['--prefix', str(prefix), '--node', str(node), '--report', str(report), '--work-dir', str(p / 'work')])
            doc = json.loads(report.read_text())
            self.assertEqual(code, 1)
            self.assertTrue(doc['prefixUnchanged'])
            self.assertTrue(doc['inputsUnchanged'])
            self.assertIn('bad candidate hunk', doc['error'])

    def test_fixture_supplies_registered_route_guard_dependencies_without_bypass(self):
        fixture = (v.HERE / v.FIXTURE).read_text(encoding='utf-8')
        guard = (v.HERE / 'route-guard-alpha2.diff').read_text(encoding='utf-8')
        self.assertIn('this.ctx.get("connection") === void 0', guard)
        self.assertIn('policy === "deny" ? policy : "required"', guard)
        self.assertIn("ctx.provide('connection', {})", fixture)
        self.assertIn("ctx.on('webserver/authorize'", fixture)
        self.assertIn("auth: 'required'", fixture)
        self.assertIn('peer: { signal: peerLifetime.signal }', fixture)
        self.assertIn('peerLifetime.abort()', fixture)
        self.assertNotIn('dshGoOpenRoutes.add', fixture)
        self.assertNotIn('dshGoRouteRejection =', fixture)
        self.assertNotIn("'authorize',", fixture)

    def test_fixture_retains_four_scenarios_and_bounded_waits(self):
        fixture = (v.HERE / v.FIXTURE).read_text(encoding='utf-8')
        self.assertEqual(fixture.count("test('"), 4)
        self.assertIn("['request', 'response', 'signal']", fixture)
        self.assertIn('originalServe.apply(this, args)', fixture)
        self.assertIn('await bounded(sourceClosed', fixture)
        self.assertIn('await bounded(finished.promise', fixture)
        self.assertNotIn('setTimeout(resolve', fixture)


if __name__ == '__main__':
    unittest.main(verbosity=2)
