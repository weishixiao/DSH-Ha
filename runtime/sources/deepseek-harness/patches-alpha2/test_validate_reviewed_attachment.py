#!/usr/bin/env python3
"""Pure logic tests; no runtime prefix or real publication execution."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('reviewed_attachment', Path(__file__).with_name('validate-reviewed-attachment.py'))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
common = v.load_common()


class AttachmentValidatorTests(unittest.TestCase):
    def test_negative_controls_are_narrow_and_require_anchors(self):
        source = 'if (previous) await previous;\nawait output.writeFile(buffer.subarray(0, bytesRead));'
        variants = v.negative_sources(source)
        self.assertNotIn('await previous', variants['withoutSerialization'])
        self.assertIn('await unlink(target)', variants['unlinkOnFailure'])
        with self.assertRaises(ValueError):
            v.negative_sources('changed helper')

    def test_negative_requires_target_assertion_not_setup_failure(self):
        out = ('not ok 5 - second publisher\n  ---\n  error: second publisher must wait before link\n'
               "  code: 'ERR_ASSERTION'\n  name: 'AssertionError'\n  ...\n")
        run = {'exitCode': 1, 'stdout': out,
               'counts': {'tests': 6, 'pass': 5, 'fail': 1, 'skipped': 0, 'cancelled': 0, 'todo': 0}}
        self.assertTrue(v.negative_accepted(run, 5, 'second publisher must wait before link'))
        for changed in [out.replace('ERR_ASSERTION', 'ENOENT'), out.replace('AssertionError', 'TypeError'),
                        out.replace('not ok 5', 'not ok 1'), out + 'unhandledRejection']:
            self.assertFalse(v.negative_accepted({**run, 'stdout': changed}, 5, 'second publisher must wait before link'))
        self.assertFalse(v.negative_accepted({**run, 'counts': {**run['counts'], 'skipped': 1}}, 5, 'second publisher must wait before link'))

    def test_six_counts_zero_skip(self):
        run = {'exitCode': 0, 'counts': {'tests': 6, 'pass': 6, 'fail': 0, 'skipped': 0, 'cancelled': 0, 'todo': 0}}
        self.assertTrue(common.accepted(run, 6))
        self.assertFalse(common.accepted({**run, 'exitCode': 1}, 6))
        self.assertFalse(common.accepted({'exitCode': None, 'error': 'test timeout'}, 6))

    def test_memory_exports_preserve_module_url_without_file_writes(self):
        script = v.script_for(Path.cwd(), {v.REL: 'const publishOhosExclusive=()=>{};const ohosPublications=new Map;'}, v.TEST)
        self.assertIn('registerHooks', script)
        self.assertIn('export { publishOhosExclusive, ohosPublications }', script)
        self.assertIn('hits!==1', script)
        self.assertNotIn('.ohos-attachment-test.mjs', script)

    def test_fixture_real_barriers_replacement_and_partial_contract(self):
        source = v.TEST.read_text(encoding='utf-8')
        self.assertEqual(source.count("test('"), 6)
        for anchor in ['await release.promise', 'second publisher must wait before link',
                       'failed publisher releases queue', 'await fs.rename(f.target, moved)',
                       "flag: 'wx'", 'replacement pathname survives failed publisher',
                       'target is visibly partial before completion', 'await fs.symlink',
                       'observedFailure', 'handles.every(h => h.fd === -1)']:
            self.assertIn(anchor, source)
        self.assertNotIn('writeFileSync', source)
        self.assertNotIn('tmpdir()', source)
        self.assertNotIn('skip:', source)

    def test_bad_hunk_and_timeout_report_nonzero_without_prefix_changes(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            prefix = p / 'prefix'
            package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True)
            package.write_text(json.dumps({'version': '0.2.3-alpha.2'}))
            node = p / 'node'; node.touch()
            report = p / 'report.json'
            argv = ['--prefix', str(prefix), '--node', str(node), '--report', str(report), '--work-dir', str(p / 'work')]
            for error in [SystemExit('bad hunk'), TimeoutError('timeout')]:
                with patch.object(v, 'validate', side_effect=error), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(v.main(argv), 1)
                doc = json.loads(report.read_text())
                self.assertFalse(doc['passed'])
                self.assertTrue(doc['prefixUnchanged'])
                self.assertEqual(doc['prefixBeforeSha256'], doc['prefixAfterSha256'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
