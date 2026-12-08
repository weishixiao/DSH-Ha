#!/usr/bin/env python3
"""Pure contract checks; no prefix or filesystem fixture execution."""
import importlib.util
from pathlib import Path
import unittest
HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('session_list_review', HERE / 'validate-reviewed-session-list.py')
m = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(m)


class Logic(unittest.TestCase):
    def record(self, arm):
        code, passed, failed = {'baseline': (1, 3, 9), 'fixed': (0, 12, 0), 'negative': (1, 11, 1)}[arm]
        blocks = {}
        if arm == 'baseline':
            blocks = {name: "error: '" + reason + "'\ncode: '" + errno + "'" for name, (reason, errno) in m.BASELINE_FAILURES.items()}
            strict = 'strict child-catalog scan skips typed bad neighbors but not errno, unknown errors, or abort'
            blocks[strict] = '''error: |-
    The validation function is expected to return "true". Received false
    Caught error:
    Error: corrupt session log "private/bad/session.v4.jsonl": requested id "bad" does not match header id "wrong-open-identity"
  code: 'ERR_ASSERTION'
  name: 'AssertionError'
  operator: 'rejects'
'''
        if arm == 'negative':
            blocks = {m.DUPLICATE: "error: 'ambiguous IDs must all be excluded'\ncode: 'ERR_ASSERTION'\nname: 'AssertionError'"}
        return dict(exitCode=code, counts=dict(tests=12, **{'pass': passed}, fail=failed, skipped=0, cancelled=0, todo=0),
                    hookHits={'target': 1, 'core': 1}, failures=blocks)

    def test_three_exact_arm_contracts(self):
        for arm in ('baseline', 'fixed', 'negative'):
            self.assertTrue(m.accepted(self.record(arm), arm))

    def test_real_strict_decoder_tap_regression(self):
        run = self.record('baseline')
        name = 'strict child-catalog scan skips typed bad neighbors but not errno, unknown errors, or abort'
        tap = 'not ok 12 - ' + name + '\n  ---\n' + run['failures'][name] + '  ...\n'
        parsed = m.failures(tap)
        self.assertEqual(set(parsed), {name})
        self.assertTrue(m.accepted({**run, 'failures': {**run['failures'], **parsed}}, 'baseline'))
        for before, after in [('Error: corrupt session log', 'SessionPersistenceCorruptionError: corrupt session log'),
                              ('wrong-open-identity', 'unrelated'), ("operator: 'rejects'", "operator: 'equal'")]:
            bad = {**run, 'failures': {**run['failures'], name: parsed[name].replace(before, after)}}
            self.assertFalse(m.accepted(bad, 'baseline'))
        for marker in ('unhandledRejection', 'uncaughtException'):
            self.assertFalse(m.accepted({**run, 'stderr': marker}, 'baseline'))

    def test_counts_exit_and_two_hooks_fail_closed(self):
        for arm in ('baseline', 'fixed', 'negative'):
            record = self.record(arm)
            self.assertFalse(m.accepted({**record, 'exitCode': 99}, arm))
            for key in ('tests', 'pass', 'fail', 'skipped', 'cancelled', 'todo'):
                self.assertFalse(m.accepted({**record, 'counts': {**record['counts'], key: 99}}, arm))
            for key in ('target', 'core'):
                self.assertFalse(m.accepted({**record, 'hookHits': {**record['hookHits'], key: 0}}, arm))

    def test_baseline_failure_reason_not_only_name(self):
        record = self.record('baseline')
        name = next(iter(record['failures']))
        for block in ("code: 'ERR_TEST_FAILURE' unrelated", "TypeError corrupt session log code: 'ERR_TEST_FAILURE'"):
            self.assertFalse(m.accepted({**record, 'failures': {**record['failures'], name: block}}, 'baseline'))

    def test_negative_requires_unique_target_assertion(self):
        record = self.record('negative')
        self.assertFalse(m.accepted({**record, 'failures': {}}, 'negative'))
        self.assertFalse(m.accepted({**record, 'failures': {m.DUPLICATE: "TypeError"}}, 'negative'))
        token = 'artifacts: artifacts.filter((artifact) => !duplicates.has(artifact.header.id))'
        self.assertEqual(m.negative_source(token), 'artifacts')
        for source in ('artifacts', token + token):
            with self.assertRaises(ValueError): m.negative_source(source)

    def test_failure_parser_and_duplicate_rejection(self):
        output = "not ok 1 - one\n  ---\n  error: 'reason'\n  ...\n"
        self.assertIn('reason', m.failures(output)['one'])
        with self.assertRaises(ValueError): m.failures(output + output)

    def test_stat_instrumentation_is_narrow_and_identical(self):
        source = 'import { rm, stat, truncate } from "node:fs/promises";'
        result = m.instrument_stat(source)
        self.assertIn('stat as realStat', result)
        self.assertIn('return realStat(path,...args)', result)
        self.assertIn('path===fault.path', result)
        for bad in ('', source + source):
            with self.assertRaises(ValueError): m.instrument_stat(bad)

    def test_hooks_use_real_core_and_private_work(self):
        prefix = Path(HERE.anchor) / 'fixture-prefix'
        work = Path(HERE.anchor) / 'fixture-work'
        overlay = {m.REL: 'import { rm, stat, truncate } from "node:fs/promises";', m.SEAM: 'REAL_CORE_SOURCE'}
        script = m.script_for(prefix, overlay, work)
        self.assertIn('REAL_CORE_SOURCE', script)
        self.assertIn('hits.core', script)
        self.assertIn('REVIEWED_SESSION_LIST_WORK', script)
        self.assertIn(str(work).replace('\\', '\\\\'), script)
        self.assertNotIn('deleted:()=>false', script)
        with self.assertRaises(ValueError): m.script_for(prefix, {**overlay, '../outside.js': 'bad'}, work)


if __name__ == '__main__':
    unittest.main(verbosity=2)
