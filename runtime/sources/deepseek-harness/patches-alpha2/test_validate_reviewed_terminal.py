"""Pure logic tests: no engine prefix, Node process or shared input is modified."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('reviewed_terminal', HERE / 'validate-reviewed-terminal.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


def tap(patched=False):
    lines = ['TAP version 13']
    names = list(v.FAILURES)
    for index in range(1, 6):
        failed = not patched and index in (1, 5)
        name = names[0 if index == 1 else 1] if failed else 'passing ' + str(index)
        lines.append(('not ok ' if failed else 'ok ') + str(index) + ' - ' + name)
        if failed:
            expected, actual = v.FAILURES[name]
            lines.extend(['  ---', "  code: 'ERR_ASSERTION'", '  expected: ' + str(expected),
                          '  actual: ' + str(actual), '  ...'])
        if index < 5:
            lines.append('# Subtest: next')
    lines.extend(['1..5', '# tests 5', '# pass ' + ('5' if patched else '3'),
                  '# fail ' + ('0' if patched else '2'), '# cancelled 0', '# skipped 0', '# todo 0'])
    return '\n'.join(lines) + '\n'


class TerminalValidatorTests(unittest.TestCase):
    def test_reviewed_fixture_identity_is_checkout_newline_independent(self):
        raw = v.TEST.read_bytes()
        lf = raw.replace(b'\r\n', b'\n')
        crlf = lf.replace(b'\n', b'\r\n')
        self.assertEqual(v.sha(lf), v.EXPECTED_TEST_SHA256)
        self.assertEqual(v.sha(crlf.replace(b'\r\n', b'\n')), v.EXPECTED_TEST_SHA256)
        self.assertNotEqual(v.sha(lf), v.sha(crlf))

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
        rt.apply_hunks.return_value = 'baseline\n' + v.GUARD + '\n' + v.SET_FLAG + '\n'
        candidate = Mock(name='candidate')
        candidate.name = v.CANDIDATE
        arms, rows = v.stage(chain, rt, Path('/fixture'), {'prior.diff': 'candidate'}, candidate)
        self.assertEqual(chain.walk.call_count, 1)
        self.assertEqual(rt.apply_hunks.call_count, 1)
        self.assertEqual(rows[0]['status'], 'applies')
        for overlay in arms.values():
            self.assertEqual(overlay[dependency], 'dependency')
        self.assertEqual(arms['baseline'][v.TARGET], 'baseline')
        self.assertNotIn(v.GUARD, arms['negative'][v.TARGET])
        self.assertNotIn(v.SET_FLAG, arms['negative'][v.TARGET])
        self.assertIn(v.GUARD, arms['patched'][v.TARGET])
        arms['negative'][dependency] = 'changed'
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

    def test_negative_requires_unique_guard_and_setter(self):
        source = v.GUARD + '\n' + v.SET_FLAG
        self.assertEqual(v.negative_source(source), '\n')
        for malformed in (v.GUARD, v.SET_FLAG, source + v.GUARD, source + v.SET_FLAG):
            with self.assertRaisesRegex(ValueError, 'exactly once'):
                v.negative_source(malformed)

    def test_complete_three_arm_oracle(self):
        for label in ('baseline', 'patched', 'negative'):
            out = tap(label == 'patched')
            run = {'exitCode': 0 if label == 'patched' else 1, 'counts': v.tap_counts(out),
                   'failures': v.failure_records(out), 'moduleHookHits': 1}
            self.assertTrue(v.accepted(run, label))
            for replacement in ({'moduleHookHits': 0}, {'moduleHookHits': 2},
                                {'counts': {**run['counts'], 'skipped': 1}},
                                {'exitCode': 7}, {'error': 'timeout'}):
                self.assertFalse(v.accepted({**run, **replacement}, label))
        run['failures'] = {'unexpected': (1, 2)}
        self.assertFalse(v.accepted(run, 'negative'))

    def test_reject_missing_duplicate_or_setup_failure_tap(self):
        for out in (tap() + '# tests 5\n', tap().replace('# skipped 0', '')):
            with self.assertRaises(ValueError):
                v.tap_counts(out)
        with self.assertRaises(ValueError):
            v.failure_records(tap().replace("code: 'ERR_ASSERTION'", "code: 'MODULE_NOT_FOUND'"))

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
        script = v.script_for(prefix, {v.TARGET: 'terminal-source',
                                      'node_modules/peer/index.cjs': 'peer-source'},
                              (prefix / 'original.test.mjs'))
        self.assertIn('registerHooks', script)
        self.assertIn('peer-source', script)
        self.assertIn('terminal-source', script)
        self.assertIn('"format": "commonjs"', script)
        self.assertLess(script.index("process.on('exit'"), script.index('await import('))
        self.assertIn('if(hits!==1)process.exitCode=1', script)

    def test_execute_requires_one_hook_and_retains_complete_output(self):
        import subprocess
        prefix, work = Path('/engine').resolve(), Path('/external-work').resolve()
        output = tap(True) + '# REVIEWED_TERMINAL_HOOK {"moduleHookHits":1,"loadedOverlayUrls":[]}\n'
        proc = subprocess.CompletedProcess([], 0, output, 'diagnostic retained')
        with patch.object(Path, 'mkdir'), patch.object(v.subprocess, 'run', return_value=proc) as run:
            result = v.execute(Path('/node'), 'memory-script', prefix, work, 'patched', 4)
        self.assertTrue(v.accepted(result, 'patched'))
        self.assertEqual(result['stdout'], output)
        self.assertEqual(result['stderr'], 'diagnostic retained')
        self.assertEqual(run.call_args.kwargs['input'], 'memory-script')
        self.assertEqual(run.call_args.kwargs['env']['DSH_PREFIX'], str(prefix))
        for broken in (tap(True), output + '# REVIEWED_TERMINAL_HOOK {}\n'):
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
