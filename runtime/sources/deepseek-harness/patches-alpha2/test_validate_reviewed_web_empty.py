"""Pure logic verification; never reads a runtime prefix or runs a browser."""
from pathlib import Path
import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('web_empty', HERE / 'validate-reviewed-web-empty.py')
v = importlib.util.module_from_spec(spec); spec.loader.exec_module(v)
common = v.load('web_empty_common_test', HERE / 'validate-reviewed-ui.py')
evidence = v.load('web_empty_evidence_test', HERE / 'validate-reviewed-llm.py')


class WebEmptyTests(unittest.TestCase):
    def test_all_original_behavior_assertions_and_case_generation_preserved(self):
        original = (v.REPO / 'runtime/tests/web-empty-reply-notice.test.mjs').read_text(encoding='utf-8')
        current = v.TEST.read_text(encoding='utf-8')
        # The extraction differs, not the original semantic fixtures/tests.
        self.assertEqual(original[original.index('function vnode('):], current[current.index('function vnode('):].replace('    recordFactoryLoad,\n', ''))
        for anchor in ['turnProcessDefinition.start', 'api.updateProcessState', 'api.processSpec',
                       'api.tailData', 'api.ChatNodeSeat', 'aria-live', 'late',
                       'foldCompletedTurns', 'max-tokens', 'interrupted']:
            self.assertIn(anchor, current)
        self.assertNotIn('functionBlock(', current)
        self.assertNotIn('slice.includes(', current)

    def test_factory_machine_proof_exact_read_and_all_invocations(self):
        source = 'complete browser source'
        proof = {'schema': 1, 'bundleReads': 1, 'bundleSha256': hashlib.sha256(source.encode()).hexdigest(),
                 'factoryLoads': ['@deepseek-ai/dsh-client-ui-chat'] * 23}
        def run(value): return {'stdout': v.MARKER + json.dumps(value) + '\n'}
        self.assertTrue(v.factory_evidence(run(proof), source)['passed'])
        for bad in [{**proof, 'bundleReads': 0}, {**proof, 'bundleReads': 2},
                    {**proof, 'bundleSha256': 'wrong'}, {**proof, 'factoryLoads': proof['factoryLoads'][:-1]},
                    {**proof, 'factoryLoads': proof['factoryLoads'] + proof['factoryLoads'][:1]}]:
            self.assertFalse(v.factory_evidence(run(bad), source)['passed'])
        self.assertFalse(v.factory_evidence({'stdout': ''}, source)['passed'])
        self.assertFalse(v.factory_evidence({'stdout': run(proof)['stdout'] * 2}, source)['passed'])

    def test_baseline_exact_observed_failures_not_generic_failure(self):
        blocks = []
        for number in v.BASELINE_FAILURES:
            if number == 19:
                detail = "error: Cannot read properties of null (reading 'props')\n  code: ERR_TEST_FAILURE\n  name: TypeError"
            else:
                detail = 'error: target no-reply assertion\n  code: ERR_ASSERTION\n  name: AssertionError'
            blocks.append('not ok %d - case\n  ---\n  %s\n  ...\n' % (number, detail))
        run = {'exitCode': 1, 'stdout': ''.join(blocks), 'counts':
               {'tests': 23, 'pass': 10, 'fail': 13, 'skipped': 0, 'cancelled': 0, 'todo': 0}}
        self.assertTrue(v.baseline_accepted(common, run))
        for bad in [run['stdout'].replace('not ok 23', 'not ok 22'),
                    run['stdout'].replace("Cannot read properties of null (reading 'props')", 'setup error'),
                    run['stdout'].replace('ERR_ASSERTION', 'MODULE_NOT_FOUND'), run['stdout'] + 'unhandledRejection']:
            self.assertFalse(v.baseline_accepted(common, {**run, 'stdout': bad}))
        self.assertFalse(v.baseline_accepted(common, {**run, 'counts': {**run['counts'], 'skipped': 1}}))

    def test_fixed_requires_twenty_three_zero_skip(self):
        run = {'exitCode': 0, 'counts': {'tests': 23, 'pass': 23, 'fail': 0, 'skipped': 0, 'cancelled': 0, 'todo': 0}}
        self.assertTrue(common.accepted(run, 23))
        self.assertFalse(common.accepted({**run, 'counts': {**run['counts'], 'tests': 4}}, 23))
        self.assertFalse(common.accepted({'exitCode': None, 'error': 'test timeout'}, 23))

    def test_script_injects_one_complete_source_boundary(self):
        script = v.script_for('complete source marker')
        self.assertIn(json.dumps('complete source marker'), script)
        self.assertNotIn("readFileSync(bundle, 'utf8')", script)
        self.assertIn('recordFactoryLoad(entry.id)', script)
        self.assertIn('Object.assign(exports', script)

    def test_error_and_input_drift_keep_report_failed(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp); prefix = p / 'prefix'
            package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True); package.write_text('{"version":"0.2.3-alpha.2"}')
            node = p / 'node'; node.write_bytes(b'one'); report = p / 'report.json'
            args = ['--prefix', str(prefix), '--node', str(node), '--report', str(report), '--work-dir', str(p / 'work')]
            for mode in ('timeout', 'drift'):
                def action(*unused):
                    if mode == 'timeout': raise TimeoutError('test timeout')
                    node.write_bytes(b'two'); return {'passed': True}
                with patch.object(v, 'input_paths', return_value={node}), patch.object(v, 'validate', side_effect=action), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(v.main(args), 1)
                result = json.loads(report.read_text())
                self.assertFalse(result['passed']); self.assertTrue(result['prefixUnchanged'])
                if mode == 'drift': self.assertFalse(result['inputsUnchanged'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
