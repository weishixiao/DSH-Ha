#!/usr/bin/env python3
"""Pure stage/negative-control contract tests; no runtime prefix execution."""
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
spec = importlib.util.spec_from_file_location('reviewed_intrinsics', Path(__file__).with_name('validate-reviewed-tool-schema-intrinsics.py'))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


class ReviewedIntrinsicTests(unittest.TestCase):
    def run_record(self, case, arm):
        equivalent = case == 'intrinsic-source'
        fail = 0 if arm == 'fixed' or equivalent and arm == 'baseline' else 1
        total = 1 if equivalent else 2
        name = v.SEMANTICS_TEST if equivalent else v.PAIR_TEST if case == 'rule-pair-fields' else v.IDENTITY_TEST
        result = {'exitCode': fail, 'moduleHookHits': {'index': 1, 'checker': 1},
                  'counts': {'tests': total, 'pass': total-fail, 'fail': fail, 'cancelled': 0, 'skipped': 0, 'todo': 0},
                  'failedTests': [name] if fail else []}
        if not equivalent:
            result['measurement'] = {'kind': 'pair-iterator' if case == 'rule-pair-fields' else 'function-source',
                                     'calls': 3 if fail else 0}
        return result

    def test_three_arm_counts_and_exact_failed_test_contract(self):
        for case in v.CASES:
            for arm in ['baseline', 'fixed', 'negative']:
                good = self.run_record(case, arm)
                self.assertTrue(v.accepted(good, case, arm))
                for key in ['tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo']:
                    bad = {**good, 'counts': {**good['counts'], key: good['counts'][key]+1}}
                    self.assertFalse(v.accepted(bad, case, arm))
                self.assertFalse(v.accepted({**good, 'moduleHookHits': {'index': 1, 'checker': 0}}, case, arm))
                self.assertFalse(v.accepted({**good, 'failedTests': ['wrong failure']}, case, arm))
                self.assertFalse(v.accepted({**good, 'error': 'import error'}, case, arm))
        self.assertEqual(self.run_record('intrinsic-source', 'baseline')['exitCode'], 0)
        self.assertEqual(self.run_record('intrinsic-source', 'fixed')['exitCode'], 0)

    def test_mechanism_failures_need_positive_measurement_not_environment_failure(self):
        for case in ['rule-pair-fields', 'local-intrinsic-identity']:
            good = self.run_record(case, 'negative')
            for measure in [{}, {'kind': good['measurement']['kind'], 'calls': 0},
                            {'kind': good['measurement']['kind'], 'calls': True}]:
                self.assertFalse(v.accepted({**good, 'measurement': measure}, case, 'negative'))

    def test_exact_original_hunk_shapes_and_reversible_negatives(self):
        examples = {
            'intrinsic-source': ('x === ' + v.NATIVE_TEMPLATE, 'x === ' + v.NATIVE_TERNARY),
            'rule-pair-fields': ('for (' + v.PAIR_BEFORE + ') {}', 'for (' + v.PAIR_AFTER + ') {}'),
            'local-intrinsic-identity': ('ok && Function.prototype.toString.call(constructor) === ' + v.NATIVE_TERNARY,
                'ok && (' + v.IDENTITY_CLAUSE + 'Function.prototype.toString.call(constructor) === ' + v.NATIVE_TERNARY + ')'),
        }
        for case, (before, fixed) in examples.items():
            self.assertTrue(v.source_shapes(case, before, fixed)['exactSingleTransformation'])
            negative, evidence = v.negative_source(case, before, fixed)
            self.assertEqual(evidence['editMatches'], 1)
            self.assertEqual(negative == before, case != 'intrinsic-source')
            with self.assertRaises(ValueError): v.negative_source(case, before, fixed + fixed)
            with self.assertRaises(ValueError): v.source_shapes(case, before, fixed + 'extra')

    def test_candidates_only_change_original_headers(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / 'port.diff'
            for case in v.CASES:
                original = v.REPO / 'runtime/patches' / ('tool-schema-' + case + '.diff')
                raw = original.read_bytes()
                renamed = raw.replace(v.OLD_CHECKER.encode(), v.CHECKER.encode())
                p.write_bytes(renamed); v.check_candidate(p, original)
                p.write_bytes(renamed + b'\n')
                with self.assertRaises(ValueError): v.check_candidate(p, original)

    def test_public_index_checker_and_complete_dependencies_in_hook(self):
        script = v.script_for(Path.cwd(), {v.INDEX: 'export const publicIndex=1;',
            v.CHECKER: 'export const checker=1;', 'node_modules/dep.js': 'export const predecessor=1;'}, 'intrinsic-source')
        for item in ['publicIndex=1', 'checker=1', 'predecessor=1', 'hits.index!==1', 'hits.checker!==1', 'REVIEWED_SCHEMA_CASE']:
            self.assertIn(item, script)
        fixture = (v.HERE / v.FIXTURE).read_text(encoding='utf-8')
        self.assertIn('await import(process.env.REVIEWED_SCHEMA_INDEX)', fixture)
        self.assertIn('finally { Array.prototype[Symbol.iterator] = original; }', fixture)
        self.assertIn('finally { Function.prototype.toString = original; }', fixture)
        self.assertIn('extra: true', fixture); self.assertIn('vm.runInNewContext', fixture)

    def test_output_parser_requires_unique_hook_and_optional_single_measurement(self):
        for case in v.CASES:
            run_record = self.run_record(case, 'fixed')
            output = '\n'.join('# %s %s' % row for row in run_record['counts'].items())
            output += '\n# REVIEWED_INTRINSIC_HOOK ' + json.dumps({'moduleHookHits': run_record['moduleHookHits']}) + '\n'
            if 'measurement' in run_record:
                output += '# # REVIEWED_INTRINSIC_MEASURE ' + json.dumps(run_record['measurement']) + '\n'
            run = v.subprocess.CompletedProcess(['node'], 0, output, '')
            with patch.object(v.subprocess, 'run', return_value=run): result = v.execute(Path('/node'), '', Path.cwd(), 1)
            self.assertTrue(v.accepted(result, case, 'fixed'))
            run.stdout += '# REVIEWED_INTRINSIC_HOOK {}\n'
            with patch.object(v.subprocess, 'run', return_value=run): result = v.execute(Path('/node'), '', Path.cwd(), 1)
            self.assertIn('error', result)

    def test_environment_timeout_and_absolute_isolation(self):
        with patch.dict(os.environ, {'PATH': 'fixture', 'NODE_OPTIONS': 'evil', 'DSH_PREFIX': 'evil', 'API_KEY': 'fixture'}, clear=True):
            self.assertEqual(v.environment(), {'PATH': 'fixture'})
        with patch.object(v.subprocess, 'run', side_effect=v.subprocess.TimeoutExpired(['node'], 1)):
            self.assertFalse(v.accepted(v.execute(Path('/node'), '', Path.cwd(), 1), 'intrinsic-source', 'negative'))
        with self.assertRaises(Exception): v.absolute('relative')
        with tempfile.TemporaryDirectory() as root:
            p = Path(root); node = p / 'node'; node.touch()
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                v.main(['--prefix', str(p), '--node', str(node), '--report', str(p / 'out'), '--work-dir', str(p / 'work')])

    def test_input_drift_blocks_green_behavior(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root); prefix = p / 'prefix'; package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True); package.write_text(json.dumps({'version': '0.2.3-alpha.2'}))
            node = p / 'node'; node.touch(); report = p / 'report.json'
            with patch.object(v, 'inputs', side_effect=[{'fixture': 'before'}, {'fixture': 'after'}]), \
                 patch.object(v, 'validate', return_value={'passed': True}), contextlib.redirect_stdout(io.StringIO()):
                code = v.main(['--prefix', str(prefix), '--node', str(node), '--report', str(report), '--work-dir', str(p / 'work')])
            document = json.loads(report.read_text())
            self.assertEqual(code, 1); self.assertTrue(document['prefixUnchanged']); self.assertFalse(document['inputsUnchanged'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
