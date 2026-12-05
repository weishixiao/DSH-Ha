"""Pure logic tests: no engine prefix, Node process or shared input is modified."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('reviewed_terminal_clock', HERE / 'validate-reviewed-terminal-clock.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


def tap(patched=False):
    lines = ['TAP version 13']
    for index in range(1, 8):
        failed = not patched and index in (2, 3, 4, 5, 6)
        name = v.WALL_JUMP_TESTS[index - 2] if failed else 'passing ' + str(index)
        lines.append(('not ok ' if failed else 'ok ') + str(index) + ' - ' + name)
        if failed:
            lines.extend(['  ---', "  code: 'ERR_ASSERTION'", '  expected: 3000', '  actual: 50',
                          '  ...'])
        if index < 7:
            lines.append('# Subtest: next')
    lines.extend(['1..7', '# tests 7', '# pass ' + ('7' if patched else '2'),
                  '# fail ' + ('0' if patched else '5'), '# cancelled 0', '# skipped 0', '# todo 0'])
    return '\n'.join(lines) + '\n'


class TerminalClockValidatorTests(unittest.TestCase):
    def test_stage_freezes_one_full_predecessor_overlay(self):
        chain = Mock()
        dependency = 'node_modules/dependency/lib/index.js'
        def walk(rt, repo, prefix, target, **kwargs):
            self.assertEqual(target, 'ohos')
            self.assertEqual(kwargs['stop_before'], v.ORIGINAL)
            self.assertIs(kwargs['strict_ports'], True)
            self.assertEqual(kwargs['ports'], {'prior.diff': 'candidate'})
            kwargs['overlay_out'].update({v.TARGET: 'baseline', dependency: 'dependency'})
            return [{'patch': 'prior.diff', 'status': 'applies'}]
        chain.walk.side_effect = walk
        rt = Mock()
        rt.parse_unified_diff.return_value = [(v.TARGET, ['hunk'])]
        rt.apply_hunks.return_value = 'baseline\nperformance.now()\n'
        candidate = Mock(name='candidate')
        candidate.name = v.CANDIDATE
        arms, rows = v.stage(chain, rt, Path('/fixture'), {'prior.diff': 'candidate'}, candidate)
        self.assertEqual(chain.walk.call_count, 1)
        self.assertEqual(rt.apply_hunks.call_count, 1)
        self.assertEqual(rows[0]['status'], 'applies')
        for overlay in arms.values():
            self.assertEqual(overlay[dependency], 'dependency')
        self.assertEqual(arms['baseline'][v.TARGET], 'baseline')
        self.assertIn('performance.now()', arms['patched'][v.TARGET])
        arms['patched'][dependency] = 'changed'
        self.assertEqual(arms['baseline'][dependency], 'dependency')

    def test_registered_port_failure_propagates(self):
        chain = Mock()
        chain.walk.side_effect = ValueError('Registered port failed')
        with self.assertRaisesRegex(ValueError, 'Registered port failed'):
            v.stage(chain, Mock(), Path('/fixture'), {}, Mock())

    def test_reject_candidate_other_targets(self):
        chain, rt = Mock(), Mock()
        chain.walk.return_value = []
        rt.parse_unified_diff.return_value = [('unrelated.js', ['hunk'])]
        with self.assertRaisesRegex(ValueError, 'exactly the terminal target'):
            v.stage(chain, rt, Path('/fixture'), {}, Mock())

    def test_complete_two_arm_oracle(self):
        for label in ('baseline', 'patched'):
            out = tap(label == 'patched')
            run = {'exitCode': 0 if label == 'patched' else 1, 'counts': v.tap_counts(out),
                   'failures': v.failure_records(out), 'moduleHookHits': 1}
            self.assertTrue(v.accepted(run, label))
            if label == 'baseline':
                self.assertEqual(set(run['failures']), set(v.WALL_JUMP_TESTS))
            for replacement in ({'moduleHookHits': 0}, {'moduleHookHits': 2},
                                {'counts': {**run['counts'], 'skipped': 1}},
                                {'counts': {**run['counts'], 'pass': 3}},
                                {'exitCode': 7}, {'error': 'timeout'}):
                self.assertFalse(v.accepted({**run, **replacement}, label))
        run['failures'] = {'unexpected': True}
        self.assertFalse(v.accepted(run, 'baseline'))
        run['failures'] = set(v.WALL_JUMP_TESTS) - {v.WALL_JUMP_TESTS[0]}
        self.assertFalse(v.accepted(run, 'baseline'))

    def test_reject_missing_duplicate_or_wrong_failure_tap(self):
        for out in (tap() + '# tests 7\n', tap().replace('# skipped 0', '')):
            with self.assertRaises(ValueError):
                v.tap_counts(out)
        dup = ("not ok 2 - " + v.WALL_JUMP_TESTS[0] + "\n  ---\n  code: 'ERR_ASSERTION'\n  ...\n# Subtest: next\n"
               "not ok 2 - " + v.WALL_JUMP_TESTS[0] + "\n  ---\n  code: 'ERR_ASSERTION'\n  ...\n")
        for out in (tap().replace("code: 'ERR_ASSERTION'", "code: 'MODULE_NOT_FOUND'"),
                    dup,
                    tap().replace('  actual: 50', '  TypeError: boom')):
            with self.assertRaises(ValueError):
                v.failure_records(out)
        four = tap().replace('# fail 5', '# fail 4').replace('not ok 6 - ' + v.WALL_JUMP_TESTS[4] + '\n', '')
        parsed_four = v.failure_records(four)
        self.assertEqual(len(parsed_four), 4)
        run_four = {'exitCode': 1, 'counts': v.tap_counts(four), 'failures': parsed_four, 'moduleHookHits': 1}
        self.assertFalse(v.accepted(run_four, 'baseline'))

    def test_reviewed_fixture_sha_accepts_canonical_lf(self):
        fixture = Path(__file__).resolve().parents[3] / 'tests/terminal-readiness-clock.test.mjs'
        raw = fixture.read_bytes()
        self.assertEqual(v.sha(raw.replace(b'\r\n', b'\n')), v.EXPECTED_TEST_SHA256)
        self.assertEqual(v.sha(raw), v.sha(raw))  # raw digest reported verbatim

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
        script = v.script_for(prefix, {v.TARGET: 'clock-source',
                                      'node_modules/peer/index.cjs': 'peer-source'},
                              (prefix / 'original.test.mjs'))
        self.assertIn('registerHooks', script)
        self.assertIn('peer-source', script)
        self.assertIn('clock-source', script)
        self.assertIn('"format": "commonjs"', script)
        self.assertLess(script.index("process.on('exit'"), script.index('await import('))
        self.assertIn('if(hits!==1)process.exitCode=1', script)

    def test_execute_requires_one_hook_and_retains_complete_output(self):
        import subprocess
        prefix, work = Path('/engine').resolve(), Path('/external-work').resolve()
        output = tap(True) + '# REVIEWED_TERMINAL_CLOCK_HOOK {"moduleHookHits":1,"loadedOverlayUrls":[]}\n'
        proc = subprocess.CompletedProcess([], 0, output, 'diagnostic retained')
        with patch.object(Path, 'mkdir'), patch.object(v.subprocess, 'run', return_value=proc) as run:
            result = v.execute(Path('/node'), 'memory-script', prefix, work, 'patched', 4)
        self.assertTrue(v.accepted(result, 'patched'))
        self.assertEqual(result['stdout'], output)
        self.assertEqual(result['stderr'], 'diagnostic retained')
        self.assertEqual(run.call_args.kwargs['input'], 'memory-script')
        self.assertEqual(run.call_args.kwargs['env']['DSH_PREFIX'], str(prefix))
        for broken in (tap(True), output + '# REVIEWED_TERMINAL_CLOCK_HOOK {}\n'):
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
