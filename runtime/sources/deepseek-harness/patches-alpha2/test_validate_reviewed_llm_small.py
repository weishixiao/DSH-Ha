#!/usr/bin/env python3
"""Pure logic checks: no engine prefix, subprocess, network or filesystem writes."""
import argparse
import importlib.util
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('reviewed_llm_small', HERE / 'validate-reviewed-llm-small.py')
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


class Logic(unittest.TestCase):
    def run_record(self, fixed=True):
        case = m.CASES['text']
        return {'exitCode': 0 if fixed else 1, 'targetHookHits': 1,
                'counts': dict(tests=2, **{'pass': 2 if fixed else 1}, fail=0 if fixed else 1,
                               skipped=0, cancelled=0, todo=0),
                'stdout': '' if fixed else "not ok 1 - " + case['red'] + "\n  ---\n  code: 'ERR_ASSERTION'\n  name: 'AssertionError'\n  ...\n"}

    def test_fixed_count_and_hook_fail_closed(self):
        good = self.run_record()
        self.assertTrue(m.accepted(good, m.CASES['text'], True))
        for field, value in [('exitCode', 1), ('targetHookHits', 0), ('error', 'bad output')]:
            self.assertFalse(m.accepted({**good, field: value}, m.CASES['text'], True))
        for counter in ('tests', 'pass', 'fail', 'skipped', 'cancelled', 'todo'):
            bad = {**good, 'counts': {**good['counts'], counter: 99}}
            self.assertFalse(m.accepted(bad, m.CASES['text'], True))

    def test_baseline_requires_exact_assertion(self):
        run = self.run_record(False)
        self.assertTrue(m.accepted(run, m.CASES['text'], False))
        for old, new in [('ERR_ASSERTION', 'TYPE_ERROR'), ('AssertionError', 'TypeError'),
                         (m.CASES['text']['red'], 'unrelated failure')]:
            self.assertFalse(m.accepted({**run, 'stdout': run['stdout'].replace(old, new)}, m.CASES['text'], False))

    def test_counter_duplicates_and_missing(self):
        tap = ''.join('# ' + k + ' 0\n' for k in ('tests', 'pass', 'fail', 'skipped', 'cancelled', 'todo'))
        self.assertEqual(m.counts(tap)['tests'], 0)
        for broken in (tap + '# tests 0\n', tap.replace('# todo 0\n', '')):
            with self.assertRaises(ValueError):
                m.counts(broken)

    def test_absolute_and_disjoint_paths(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            m.absolute('relative')
        root = HERE.anchor
        prefix, work, report = Path(root) / 'immutable-fixture', Path(root) / 'private-fixture', Path(root) / 'report-fixture.json'
        m.isolated(prefix, work, report)
        for badwork, badreport in ((prefix / 'work', report), (Path(root), report), (work, prefix / 'report')):
            with self.assertRaises(ValueError):
                m.isolated(prefix, badwork, badreport)

    def test_stage_snapshot_is_per_original_and_candidate_explicit(self):
        case = m.CASES['text']
        class Chain:
            @staticmethod
            def walk(rt, repo, prefix, target, **kw):
                self.assertEqual(kw['stop_before'], case['original'])
                self.assertTrue(kw['strict_ports'])
                kw['overlay_out'][case['target']] = 'before'
                return [{'patch': 'earlier.diff', 'status': 'applies'}]
        class Candidate:
            name = 'explicit.diff'
            def read_text(self, **kw):
                return 'candidate'
        class Rt:
            @staticmethod
            def parse_unified_diff(text):
                return [(case['target'], [('before', 'after')])]
            @staticmethod
            def apply_hunks(raw, hunks, name):
                self.assertEqual(raw, 'before')
                self.assertEqual(name, 'explicit.diff')
                return 'after'
        arms, rows = m.stage(Chain, Rt, Path(HERE.anchor) / 'unused', {}, case, Candidate())
        self.assertEqual(arms['baseline'][case['target']], 'before')
        self.assertEqual(arms['fixed'][case['target']], 'after')
        self.assertEqual(len(rows), 1)

    def test_stage_rejects_wrong_targets_and_hunks(self):
        case = m.CASES['text']
        class Chain:
            @staticmethod
            def walk(*args, **kw):
                return []
        class Candidate:
            def read_text(self, **kw):
                return 'candidate'
        class Rt:
            @staticmethod
            def parse_unified_diff(text):
                return [('elsewhere.js', [('before', 'after')])]
        with self.assertRaises(ValueError):
            m.stage(Chain, Rt, Path(HERE.anchor) / 'unused', {}, case, Candidate())

    def test_script_preserves_fixture_and_exports_only_in_memory(self):
        case = m.CASES['text']
        prefix = Path(HERE.anchor) / 'immutable-fixture'
        source = 'function textOnlyContext() {}'
        script = m.script_for(prefix, {case['target']: source}, case)
        self.assertIn('export { textOnlyContext }', script)
        self.assertIn('registerHooks', script)
        self.assertIn('targetHookHits', script)
        self.assertIn(case['test'].as_uri(), script)
        self.assertNotIn('writeFile', script)
        self.assertEqual(source, 'function textOnlyContext() {}')
        with self.assertRaises(ValueError):
            m.script_for(prefix, {'../escape.js': 'bad'}, case)


if __name__ == '__main__':
    unittest.main(verbosity=2)
