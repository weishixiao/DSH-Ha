"""Pure logic tests: no engine prefix, Node process or shared input is modified."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('reviewed_plan_mode', HERE / 'validate-reviewed-plan-mode.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


def tap(patched=False):
    lines = ['TAP version 13']
    for index in range(1, 6):
        failed = not patched and index == 2
        name = v.FAILED_CASE if failed else 'passing ' + str(index)
        lines.append(('not ok ' if failed else 'ok ') + str(index) + ' - ' + name)
        if failed:
            lines.extend(['  ---', "  code: 'ERR_ASSERTION'", '  ...'])
        if index < 5:
            lines.append('# Subtest: next')
    lines.extend(['1..5', '# tests 5', '# pass ' + ('5' if patched else '4'),
                  '# fail ' + ('0' if patched else '1'), '# cancelled 0', '# skipped 0', '# todo 0'])
    return '\n'.join(lines) + '\n'


class PlanModeValidatorTests(unittest.TestCase):
    def test_stage_freezes_overlay_and_applies_both_candidates(self):
        chain = Mock()
        dependency = 'node_modules/dependency/lib/index.js'
        def walk(rt, repo, prefix, target, **kwargs):
            self.assertEqual(target, 'ohos')
            self.assertEqual(kwargs['stop_before'], v.ORIGINAL)
            self.assertIs(kwargs['strict_ports'], True)
            self.assertEqual(kwargs['ports'].get(v.PENDING_ORIGINAL), v.PENDING_CANDIDATE)
            kwargs['overlay_out'].update({v.TARGET: 'baseline', dependency: 'dependency'})
            return [{'patch': 'prior.diff', 'status': 'applies'}]
        chain.walk.side_effect = walk
        rt = Mock()
        rt.parse_unified_diff.return_value = [(v.TARGET, ['h1'])]
        def apply_hunks(raw, hunks, label):
            return raw + (v.FIXED_FOLD if label == v.CANDIDATE else '')
        rt.apply_hunks.side_effect = apply_hunks
        candidate = Mock(name='candidate')
        candidate.name = v.CANDIDATE
        pending = Mock(name='pending')
        pending.name = v.PENDING_CANDIDATE
        arms, rows = v.stage(chain, rt, Path('/fixture'), {'prior.diff': 'candidate', v.PENDING_ORIGINAL: v.PENDING_CANDIDATE}, candidate, pending)
        self.assertEqual(chain.walk.call_count, 1)
        self.assertEqual(rows[0]['status'], 'applies')
        for overlay in arms.values():
            self.assertEqual(overlay[dependency], 'dependency')
        self.assertEqual(arms['baseline'][v.TARGET], 'baseline')
        self.assertIn(v.FIXED_FOLD, arms['patched'][v.TARGET])
        self.assertNotIn(v.FIXED_FOLD, arms['negative'][v.TARGET])
        self.assertIn(v.PRISTINE_FOLD, arms['negative'][v.TARGET])
        arms['patched'][dependency] = 'changed'
        self.assertEqual(arms['baseline'][dependency], 'dependency')

    def test_registered_port_failure_propagates(self):
        chain = Mock()
        chain.walk.side_effect = ValueError('Registered port failed')
        with self.assertRaisesRegex(ValueError, 'Registered port failed'):
            v.stage(chain, Mock(), Path('/fixture'), {}, Mock(), Mock())

    def test_reject_candidate_other_targets(self):
        chain, rt = Mock(), Mock()
        chain.walk.return_value = []
        rt.parse_unified_diff.return_value = [('unrelated.js', ['hunk'])]
        with self.assertRaisesRegex(ValueError, 'exactly the plan target'):
            v.stage(chain, rt, Path('/fixture'), {}, Mock(), Mock())

    def test_negative_must_revert_exactly_the_failed_command_fold(self):
        patched = 'x\n' + v.FIXED_FOLD + '\n'
        negative = patched.replace(v.FIXED_FOLD, v.PRISTINE_FOLD, 1)
        self.assertNotIn(v.FIXED_FOLD, negative)
        self.assertIn(v.PRISTINE_FOLD, negative)

    def test_complete_three_arm_oracle(self):
        for label in ('baseline', 'patched', 'negative'):
            out = tap(label == 'patched')
            run = {'exitCode': 0 if label == 'patched' else 1, 'counts': v.tap_counts(out),
                   'failures': v.failure_names(out), 'moduleHookHits': 1}
            self.assertTrue(v.accepted(run, label))
            for replacement in ({'moduleHookHits': 0}, {'moduleHookHits': 2},
                                {'counts': {**run['counts'], 'skipped': 1}},
                                {'counts': {**run['counts'], 'fail': 2}},
                                {'exitCode': 7}, {'error': 'timeout'}):
                self.assertFalse(v.accepted({**run, **replacement}, label))
        run['failures'] = {'unexpected': True}
        self.assertFalse(v.accepted(run, 'baseline'))
        run['failures'] = set()
        self.assertFalse(v.accepted(run, 'baseline'))

    def test_reject_missing_or_duplicate_tap(self):
        for out in (tap() + '# tests 5\n', tap().replace('# skipped 0', '')):
            with self.assertRaises(ValueError):
                v.tap_counts(out)
        dup = ('not ok 2 - ' + v.FAILED_CASE + '\n  ---\n  code: \'ERR_ASSERTION\'\n  ...\n'
               'not ok 2 - ' + v.FAILED_CASE + '\n  ---\n  code: \'ERR_ASSERTION\'\n  ...\n')
        with self.assertRaises(ValueError):
            v.failure_names(dup)

    def test_environment_removes_injection_credentials_and_selectors(self):
        with patch.dict(os.environ, {'NODE_OPTIONS': '--import evil', 'API_KEY': 'fixture',
                                    'DSH_TEST_PREFIX': '/wrong', 'DSH_PREFIX': '/wrong',
                                    'HTTPS_PROXY': 'fixture', 'PATH': 'launch'}, clear=True):
            env = v.clean_environment(Path('/prefix'), Path('/work/temp'))
        self.assertEqual(set(env), {'PATH', 'DSH_PREFIX', 'TEMP', 'TMP', 'TMPDIR'})
        self.assertEqual(env['DSH_PREFIX'], str(Path('/prefix')))
        self.assertEqual(env['TEMP'], str(Path('/work/temp')))

    def test_script_installs_full_overlay_and_exit_hook_before_original_test(self):
        prefix = Path('C:/fixture').absolute()
        script = v.script_for(prefix, {v.TARGET: 'plan-source',
                                      'node_modules/peer/index.cjs': 'peer-source'},
                              (prefix / 'original.test.mjs'))
        self.assertIn('registerHooks', script)
        self.assertIn('peer-source', script)
        self.assertIn('plan-source', script)
        self.assertIn('"format": "commonjs"', script)
        self.assertLess(script.index("process.on('exit'"), script.index('await import('))
        self.assertIn('if(hits!==1)process.exitCode=1', script)

    def test_execute_requires_one_hook_and_retains_complete_output(self):
        import subprocess
        prefix, work = Path('/engine').resolve(), Path('/external-work').resolve()
        output = tap(True) + '# REVIEWED_PLAN_MODE_HOOK {"moduleHookHits":1,"loadedOverlayUrls":[]}\n'
        proc = subprocess.CompletedProcess([], 0, output, 'diagnostic retained')
        with patch.object(Path, 'mkdir'), patch.object(v.subprocess, 'run', return_value=proc) as run:
            result = v.execute(Path('/node'), 'memory-script', prefix, work, 'patched', 4)
        self.assertTrue(v.accepted(result, 'patched'))
        self.assertEqual(result['stdout'], output)
        self.assertEqual(result['stderr'], 'diagnostic retained')
        self.assertEqual(run.call_args.kwargs['input'], 'memory-script')
        self.assertEqual(run.call_args.kwargs['env']['DSH_PREFIX'], str(prefix))
        for broken in (tap(True), output + '# REVIEWED_PLAN_MODE_HOOK {}\n'):
            with patch.object(Path, 'mkdir'), patch.object(v.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, broken, '')):
                self.assertIn('error', v.execute(Path('/node'), '', prefix, work, 'patched', 4))
        with patch.object(Path, 'mkdir'), patch.object(v.subprocess, 'run', side_effect=subprocess.TimeoutExpired([], 4)):
            self.assertEqual(v.execute(Path('/node'), '', prefix, work, 'patched', 4)['error'], 'test timeout')

    def test_temporary_directory_inside_prefix_rejected(self):
        prefix = Path('/engine').resolve()
        with self.assertRaisesRegex(ValueError, 'inside prefix'):
            v.execute(Path('/node'), '', prefix, prefix / 'work', 'baseline', 4)

    def test_paths_require_absolute(self):
        with self.assertRaises(Exception):
            v.absolute('relative')
        self.assertTrue(v.absolute(str(Path.cwd())).is_absolute())


if __name__ == '__main__':
    unittest.main()
