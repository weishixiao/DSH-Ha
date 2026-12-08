#!/usr/bin/env python3
"""Pure evidence-oracle tests; never opens an engine prefix."""
import importlib.util
from pathlib import Path
import unittest
HERE = Path(__file__).resolve().parent
s = importlib.util.spec_from_file_location('dashscope_review', HERE / 'validate-reviewed-dashscope-role.py')
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)

class Contract(unittest.TestCase):
    def record(self, suite, arm):
        red = suite == 'matrix' and arm != 'fixed'; tests = 5 if suite == 'original' else 18
        blocks = {n: "error: 'instruction role boundary'\ncode: 'ERR_ASSERTION'\nname: 'AssertionError'\nactual: 'developer'\nexpected: 'system'" for n in m.CROSS} if red else {}
        return {'exitCode': 1 if red else 0, 'hookHits': 1, 'failures': blocks,
                'counts': dict(tests=tests, **{'pass': tests - (7 if red else 0)}, fail=7 if red else 0, skipped=0, cancelled=0, todo=0)}

    def test_six_exact_arms(self):
        for suite in ('original','matrix'):
            for arm in ('baseline','fixed','negative'):
                self.assertTrue(m.accepted(self.record(suite,arm),suite,arm))

    def test_failures_limited_to_cross_provider_cases(self):
        run=self.record('matrix','baseline')
        self.assertEqual(len(run['failures']),7)
        self.assertFalse(m.accepted({**run,'failures':{**run['failures'],'boundary HTTP protocol':'bad'}},'matrix','baseline'))
        for name, block in run['failures'].items():
            for old,new in [('ERR_ASSERTION','ERR_TEST_FAILURE'),('AssertionError','TypeError'),("actual: 'developer'","actual: 'system'"),('instruction role boundary','wrong assertion')]:
                bad={**run,'failures':{**run['failures'],name:block.replace(old,new)}}
                self.assertFalse(m.accepted(bad,'matrix','baseline'))

    def test_counts_and_hook_and_async_faults_fail_closed(self):
        run=self.record('matrix','fixed')
        for counter in ('tests','pass','fail','skipped','cancelled','todo'):
            self.assertFalse(m.accepted({**run,'counts':{**run['counts'],counter:99}},'matrix','fixed'))
        self.assertFalse(m.accepted({**run,'hookHits':0},'matrix','fixed'))
        for marker in ('unhandledRejection','uncaughtException','LOADER_HOOK_MISS'):
            self.assertFalse(m.accepted({**run,'stderr':marker},'matrix','fixed'))

    def test_inverse_restores_only_guard_not_old_sdk_semantics(self):
        token='supportsDeveloperRole: !isDashScopeOpenAI && isOpenAI,'
        self.assertEqual(m.inverse_guard('prefix\n'+token+'\nsuffix'),'prefix\nsupportsDeveloperRole: isOpenAI,\nsuffix')
        for value in ('',token+token):
            with self.assertRaises(ValueError):m.inverse_guard(value)

    def test_failure_block_parser_is_exact(self):
        tap="not ok 1 - target\n  ---\n  error: 'role'\n  ...\n"
        self.assertEqual(set(m.failed_cases(tap)),{'target'})
        with self.assertRaises(ValueError):m.failed_cases(tap+tap)

    def test_matrix_count_distinct_boundaries_and_original_untouched(self):
        source=m.MATRIX.read_text(encoding='utf-8')
        self.assertEqual(source.count("  ['"),18)
        for path in ('/compatible-mode/v10','/v10/compatible-mode/v1','/foo/compatible-mode/v1'):
            self.assertIn(path,source)
        self.assertIn('new Request(input, init)',source)
        self.assertIn('instruction role boundary',source)
        self.assertNotIn('detectCompat(',source)
        self.assertEqual(source.count("'cross "),7)

    def test_default_map_is_loaded_and_always_bound(self):
        source=Path(m.__file__).read_text(encoding='utf-8')
        self.assertIn("default=HERE / 'port-map.txt'",source)
        self.assertIn('ports = chain.load_ports(predecessor_map, REPO)',source)
        self.assertIn("inputs['map'] = predecessor_map",source)
        self.assertNotIn('if a.predecessor_map else {}',source)

    def test_hook_serves_source_at_actual_target_url(self):
        prefix=Path(HERE.anchor)/'fixture-prefix';test=Path(HERE.anchor)/'fixture.mjs'
        script=m.script_for(prefix,{m.REL:'const example=1;'},test)
        self.assertIn('const example=1;',script)
        self.assertIn('hits!==1',script)
        self.assertIn(test.as_uri(),script)
        self.assertNotIn('writeFile',script)
        with self.assertRaises(ValueError):m.script_for(prefix,{'../escape.js':'bad'},test)

if __name__=='__main__':unittest.main(verbosity=2)
