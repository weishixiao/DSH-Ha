"""Pure tests for finite PM update acceptance; never opens an engine prefix."""
import importlib.util
import json
from urllib.parse import unquote
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

v = load('reviewed_pm', HERE / 'validate-reviewed-pm-update.py')
common = load('reviewed_pm_common_test', HERE / 'validate-reviewed-terminal.py')


# Verbatim full TAP from lead-behavior-verification/pm01-exclusive-corrected.json.
# Offline capture: no report file or engine prefix is required by these tests.
CAPTURED_PM01_REPORT_SHA256 = '71fb571d8298a70e592e49e8a43d710081150cd1d8650fb69bbac5294eaa0b05'
CAPTURED_PM01_RUNS = {'baseline': {'stdout': 'TAP version 13\n# Subtest: pm01 disable-during-check\nnot ok 1 - pm01 disable-during-check\n  ---\n  duration_ms: 167.9506\n  type: \'test\'\n  location: \'E:\\\\default-workspace\\\\work\\\\dsh-alpha2-migration\\\\runtime\\\\sources\\\\deepseek-harness\\\\patches-alpha2\\\\reviewed-pm-update.test.mjs:109:6\'\n  failureType: \'testCodeFailure\'\n  error: |-\n    Expected values to be strictly equal:\n    \n    1 !== 0\n    \n  code: \'ERR_ASSERTION\'\n  name: \'AssertionError\'\n  expected: 0\n  actual: 1\n  operator: \'strictEqual\'\n  stack: |-\n    TestContext.<anonymous> (file:///E:/default-workspace/work/dsh-alpha2-migration/runtime/sources/deepseek-harness/patches-alpha2/reviewed-pm-update.test.mjs:120:12)\n    async Test.run (node:internal/test_runner/test:1409:7)\n    async startSubtestAfterBootstrap (node:internal/test_runner/harness:387:3)\n  ...\n# Subtest: pm01 enable-during-check\nok 2 - pm01 enable-during-check\n  ---\n  duration_ms: 12.5851\n  type: \'test\'\n  ...\n# Subtest: pm01 enabled-control\nok 3 - pm01 enabled-control\n  ---\n  duration_ms: 11.2057\n  type: \'test\'\n  ...\n# Subtest: pm01 disabled-control\nok 4 - pm01 disabled-control\n  ---\n  duration_ms: 11.6127\n  type: \'test\'\n  ...\n1..4\n# tests 4\n# suites 0\n# pass 3\n# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 206.7933\n# REVIEWED_TERMINAL_HOOK {"moduleHookHits":1,"loadedOverlayUrls":["file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-app-boot/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/cordis/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-home-paths/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-atomic-write/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-plugin-manager/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/schemastery/lib/index.mjs","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-plugin-detail/lib/index.js"]}\n', 'exitCode': 1}, 'fixed': {'stdout': 'TAP version 13\n# Subtest: pm01 disable-during-check\nok 1 - pm01 disable-during-check\n  ---\n  duration_ms: 167.4522\n  type: \'test\'\n  ...\n# Subtest: pm01 enable-during-check\nok 2 - pm01 enable-during-check\n  ---\n  duration_ms: 14.2759\n  type: \'test\'\n  ...\n# Subtest: pm01 enabled-control\nok 3 - pm01 enabled-control\n  ---\n  duration_ms: 11.9432\n  type: \'test\'\n  ...\n# Subtest: pm01 disabled-control\nok 4 - pm01 disabled-control\n  ---\n  duration_ms: 11.2713\n  type: \'test\'\n  ...\n1..4\n# tests 4\n# suites 0\n# pass 4\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 208.4506\n# REVIEWED_TERMINAL_HOOK {"moduleHookHits":1,"loadedOverlayUrls":["file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-app-boot/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/cordis/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-home-paths/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-atomic-write/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-plugin-manager/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/schemastery/lib/index.mjs","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-plugin-detail/lib/index.js"]}\n', 'exitCode': 0}, 'negative': {'stdout': 'TAP version 13\n# Subtest: pm01 disable-during-check\nnot ok 1 - pm01 disable-during-check\n  ---\n  duration_ms: 160.9902\n  type: \'test\'\n  location: \'E:\\\\default-workspace\\\\work\\\\dsh-alpha2-migration\\\\runtime\\\\sources\\\\deepseek-harness\\\\patches-alpha2\\\\reviewed-pm-update.test.mjs:109:6\'\n  failureType: \'testCodeFailure\'\n  error: |-\n    Expected values to be strictly equal:\n    \n    1 !== 0\n    \n  code: \'ERR_ASSERTION\'\n  name: \'AssertionError\'\n  expected: 0\n  actual: 1\n  operator: \'strictEqual\'\n  stack: |-\n    TestContext.<anonymous> (file:///E:/default-workspace/work/dsh-alpha2-migration/runtime/sources/deepseek-harness/patches-alpha2/reviewed-pm-update.test.mjs:120:12)\n    async Test.run (node:internal/test_runner/test:1409:7)\n    async startSubtestAfterBootstrap (node:internal/test_runner/harness:387:3)\n  ...\n# Subtest: pm01 enable-during-check\nok 2 - pm01 enable-during-check\n  ---\n  duration_ms: 11.6166\n  type: \'test\'\n  ...\n# Subtest: pm01 enabled-control\nok 3 - pm01 enabled-control\n  ---\n  duration_ms: 16.7628\n  type: \'test\'\n  ...\n# Subtest: pm01 disabled-control\nok 4 - pm01 disabled-control\n  ---\n  duration_ms: 12.3731\n  type: \'test\'\n  ...\n1..4\n# tests 4\n# suites 0\n# pass 3\n# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 205.1836\n# REVIEWED_TERMINAL_HOOK {"moduleHookHits":1,"loadedOverlayUrls":["file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-app-boot/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/cordis/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-home-paths/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-atomic-write/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-plugin-manager/lib/index.js","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/schemastery/lib/index.mjs","file:///e:/default-workspace/artifacts/lead-exclusive-ci-20261201-r1/node_modules/@deepseek-ai/dsh-plugin-detail/lib/index.js"]}\n', 'exitCode': 1}}


class ReviewedPMTests(unittest.TestCase):
    def test_three_explicit_originals_and_hashes(self):
        self.assertEqual(len(v.CASES), 3)
        self.assertEqual(v.CASES['pm03'][0], 'zzzzzzzzzzzzz-plugin-update-hmr-precondition.diff')
        for original, candidate, digest in v.CASES.values():
            self.assertTrue(original.endswith('.diff'))
            self.assertNotIn('/', candidate)
            self.assertEqual(len(digest), 64)

    def test_stage_calls_shared_strict_stop_once_per_case(self):
        for case, (original, basename, _) in v.CASES.items():
            token, _ = v.MUTATIONS[case]
            chain, rt = Mock(), Mock()
            def walk(rt, repo, prefix, target, **kwargs):
                self.assertEqual(kwargs['stop_before'], original)
                self.assertTrue(kwargs['strict_ports'])
                kwargs['overlay_out'].update({v.TARGET: 'baseline', 'node_modules/peer/index.js': 'peer'})
                return [{'patch': 'previous.diff', 'status': 'applies'}]
            chain.walk.side_effect = walk
            rt.parse_unified_diff.return_value = [(v.TARGET, ['hunk'])]
            rt.apply_hunks.return_value = 'fixed ' + token
            with patch.object(Path, 'read_text', return_value='candidate'):
                arms, rows = v.stage(chain, rt, Path('/fixture'), {}, case)
            self.assertEqual(chain.walk.call_count, 1)
            self.assertEqual(rt.apply_hunks.call_count, 1)
            self.assertEqual(arms['baseline'][v.TARGET], 'baseline')
            self.assertEqual(arms['fixed'][v.TARGET], 'fixed ' + token)
            self.assertNotIn(token, arms['negative'][v.TARGET])
            for arm in arms.values():
                self.assertEqual(arm['node_modules/peer/index.js'], 'peer')
            self.assertEqual(len(rows), 1)

    def test_shared_registered_failure_propagates(self):
        chain = Mock()
        chain.walk.side_effect = ValueError('Registered port failed')
        with self.assertRaisesRegex(ValueError, 'Registered port failed'):
            v.stage(chain, Mock(), Path('/fixture'), {}, 'pm01')

    def test_reject_multi_file_or_empty_candidate(self):
        for parsed in ([], [(v.TARGET, [])], [('wrong.js', [1])], [(v.TARGET, [1]), ('other.js', [1])]):
            chain, rt = Mock(), Mock()
            chain.walk.return_value = []
            rt.parse_unified_diff.return_value = parsed
            with patch.object(Path, 'read_text', return_value='candidate'):
                with self.assertRaisesRegex(ValueError, 'one nonempty'):
                    v.stage(chain, rt, Path('/fixture'), {}, 'pm01')

    def test_negative_mutations_unique_and_exact(self):
        for case, (old, new) in v.MUTATIONS.items():
            self.assertEqual(v.negative_source('before\n' + old + '\nafter', case), 'before\n' + new + '\nafter')
            for source in ('absent', old + '\n' + old):
                with self.assertRaisesRegex(ValueError, 'exactly once'):
                    v.negative_source(source, case)

    def test_fixed_baseline_negative_counts_and_named_assertions(self):
        for case in v.CASES:
            for arm in ('baseline', 'fixed', 'negative'):
                failures = {} if arm == 'fixed' else v.FAILURES[case]
                run = {'exitCode': 0 if arm == 'fixed' else 1, 'moduleHookHits': 1,
                       'counts': {'tests': 4, 'pass': 4-len(failures), 'fail': len(failures),
                                  'cancelled': 0, 'skipped': 0, 'todo': 0}, 'failures': failures}
                self.assertTrue(v.accepted(run, case, arm))
                for delta in ({'moduleHookHits': 0}, {'moduleHookHits': 2}, {'error': 'setup error'},
                              {'exitCode': 7}, {'counts': {**run['counts'], 'skipped': 1}},
                              {'failures': {'wrong failure': (0, 1)}}):
                    self.assertFalse(v.accepted({**run, **delta}, case, arm))

    def test_real_pm01_report_tap_regression(self):
        import re
        self.assertEqual(CAPTURED_PM01_REPORT_SHA256,
                         '71fb571d8298a70e592e49e8a43d710081150cd1d8650fb69bbac5294eaa0b05')
        for arm, captured in CAPTURED_PM01_RUNS.items():
            stdout = captured['stdout']
            hooks = re.findall(r'^# REVIEWED_TERMINAL_HOOK (.+)$', stdout, re.MULTILINE)
            self.assertEqual(len(hooks), 1)
            parsed = {'exitCode': captured['exitCode'], 'counts': common.tap_counts(stdout),
                      'failures': common.failure_records(stdout), **json.loads(hooks[0])}
            self.assertTrue(v.accepted(parsed, 'pm01', arm), arm)
            self.assertIn('ok 2 - pm01 enable-during-check', stdout)
            self.assertEqual(parsed['counts']['tests'], 4)
            if arm != 'fixed':
                self.assertEqual(parsed['counts']['pass'], 3)
                self.assertEqual(parsed['counts']['fail'], 1)
                self.assertEqual(parsed['failures'], {'pm01 disable-during-check': (0, 1)})
                extra_failure = {**parsed, 'counts': {**parsed['counts'], 'pass': 2, 'fail': 2},
                                 'failures': {**parsed['failures'], 'pm01 enable-during-check': (1, 0)}}
                self.assertFalse(v.accepted(extra_failure, 'pm01', arm))

    def test_pm02_pm03_oracles_unchanged(self):
        self.assertEqual(v.FAILURES['pm02'], {'pm02 disable-during-check': (0, 1),
                                            'pm02 enable-during-check': (1, 0)})
        self.assertEqual(v.FAILURES['pm03'], {'pm03 newer-update': (0, 1)})

    def test_memory_script_targets_pm_and_retains_complete_overlay(self):
        prefix = Path.cwd() / 'synthetic-prefix'
        temp = Path.cwd() / 'synthetic-work'
        script = v.script_for(common, prefix, {v.TARGET: 'pm-source', 'node_modules/peer/index.js': 'peer-source'}, 'pm01', temp)
        self.assertIn('pm-source', script)
        self.assertIn('peer-source', script)
        self.assertIn('const wanted=' + json.dumps(unquote((prefix / v.TARGET).as_uri()).casefold()), script)
        self.assertLess(script.index('process.env.REVIEWED_PM_CASE='), script.index('await import('))
        self.assertIn('process.env.REVIEWED_PM_WORK=', script)
        self.assertIn('if(hits!==1)process.exitCode=1', script)

    def test_real_common_loader_embedded_import_text_is_not_rewritten(self):
        prefix = Path.cwd() / 'synthetic prefix'
        overlay = {v.TARGET: 'export async function peer(){ return await import("node:fs"); }',
                   'node_modules/peer/index.cjs': 'const text = "await import(";'}
        # Invoke the actual shared generator, not a mock. Its module JSON contains
        # import text as data; counting/replacing that text was the runtime bug.
        original = common.script_for(prefix, overlay, v.FIXTURE)
        self.assertGreater(original.count('await import('), 1)
        script = v.script_for(common, prefix, overlay, 'pm01', Path.cwd())
        modules_line = next(line for line in script.splitlines() if line.startswith('const modules='))
        modules = json.loads(modules_line[len('const modules='):-1])
        pm_url = unquote((prefix / v.TARGET).as_uri()).casefold()
        self.assertEqual(modules[pm_url]['source'], overlay[v.TARGET])
        self.assertEqual(len(modules), 2)
        self.assertIn('const wanted=' + json.dumps(pm_url), script)
        self.assertIn('"format": "commonjs"', script)
        fixture_import = 'await import(' + json.dumps(v.FIXTURE.as_uri()) + ');'
        self.assertTrue(script.endswith(fixture_import + '\n'))
        self.assertLess(script.index('process.env.REVIEWED_PM_CASE='), script.index(fixture_import))
        self.assertNotIn('process.env.REVIEWED_PM_CASE=', original)

    def test_fixture_uses_actual_profile_context_overlay_key(self):
        fixture = v.FIXTURE.read_text(encoding='utf-8')
        self.assertIn('patchPath, overlayPaths: []', fixture)
        self.assertNotIn('patchPath, overlays:', fixture)

    def test_explicit_ports_rejects_conflicting_map(self):
        chain = Mock()
        chain.load_ports.return_value = {v.CASES['pm01'][0]: Path('/conflict.diff')}
        with patch.object(Path, 'resolve', lambda p, **kwargs: p):
            with self.assertRaisesRegex(ValueError, 'disagrees'):
                v.explicit_ports(chain)

    def test_explicit_manifest_does_not_need_root_registration(self):
        chain = Mock()
        chain.load_ports.return_value = {}
        with patch.object(Path, 'resolve', lambda p, **kwargs: p):
            ports = v.explicit_ports(chain)
        self.assertEqual(set(ports), {c[0] for c in v.CASES.values()})

    def test_cli_requires_absolute_paths(self):
        with self.assertRaises(Exception):
            v.absolute('relative')
        self.assertEqual(v.absolute(str(Path.cwd())), Path.cwd())


if __name__ == '__main__':
    unittest.main()
