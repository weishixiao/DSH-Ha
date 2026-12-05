#!/usr/bin/env python3
"""Portable BOM validator logic checks; never reads or executes a runtime prefix."""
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
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
spec = importlib.util.spec_from_file_location('editor_bom', HERE / 'validate-reviewed-editor-bom.py')
v = importlib.util.module_from_spec(spec); spec.loader.exec_module(v)
common = v.load('editor_bom_common', HERE / 'validate-reviewed-ui.py')


def tap(numbers):
    titles = {1: 'BOM replacement', 2: 'BOM insertion', 5: 'double BOM replacement',
              6: 'double BOM insertion', 7: 'explicit FEFF replacement remains content'}
    return ''.join('not ok %d - %s\n  ---\n' % (n, titles[n])
                   + "  code: 'ERR_ASSERTION'\n  name: 'AssertionError'\n  operator: 'deepStrictEqual'\n  ...\n" for n in numbers)


class EditorBomTests(unittest.TestCase):
    def test_original_nine_case_table_and_every_original_assertion_preserved(self):
        original = (REPO / 'runtime/tests/str-editor-bom.test.mjs').read_text(encoding='utf-8')
        fixture = (HERE / 'reviewed-editor-bom.test.mjs').read_text(encoding='utf-8')
        self.assertIn(original[original.index('const cases = ['):original.index('for (const [name, before')], fixture)
        for line in original.splitlines():
            if 'assert.' in line: self.assertIn(line, fixture)
        self.assertIn('ctx.tools.execute({', fixture)
        self.assertNotIn('replaceInFile(', fixture)
        self.assertNotIn('insertInFile(', fixture)

    def test_real_alpha2_initialization_and_public_dispatch(self):
        source = (HERE / 'reviewed-editor-bom.test.mjs').read_text(encoding='utf-8')
        self.assertLess(source.index('ctx.plugin(projection.default)'), source.index('ctx.plugin(prompt.default,'))
        for anchor in ['projection.SessionProjectionRegistry', 'prompt.SystemPrompt', 'tools.ToolsService',
                       'native.NativeToolExecutor', 'filesystem.LocalFileSystem', "tool.name === 'str_replace_editor'"]:
            self.assertIn(anchor, source)
        self.assertNotIn('ctx.provide(', source)

    def test_exact_baseline_and_negative_byte_failures(self):
        for numbers in ([1, 2, 5, 6, 7], [1, 5, 7]):
            run = {'exitCode': 1, 'stdout': tap(numbers),
                   'counts': {'tests': 9, 'pass': 9-len(numbers), 'fail': len(numbers), 'cancelled': 0, 'skipped': 0, 'todo': 0}}
            self.assertTrue(v.byte_failures(common, run, numbers))
            for output in [run['stdout'].replace('deepStrictEqual', 'strictEqual'),
                           run['stdout'].replace('AssertionError', 'TypeError'),
                           run['stdout'].replace('ERR_ASSERTION', 'ERR_TEST_FAILURE'),
                           run['stdout'] + 'unhandledRejection']:
                self.assertFalse(v.byte_failures(common, {**run, 'stdout': output}, numbers))
            self.assertFalse(v.byte_failures(common, {**run, 'counts': {**run['counts'], 'skipped': 1}}, numbers))

    def test_fixed_requires_nine_zero_skips(self):
        run = {'exitCode': 0, 'counts': {'tests': 9, 'pass': 9, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 0}}
        self.assertTrue(common.accepted(run, 9))
        self.assertFalse(common.accepted({**run, 'counts': {**run['counts'], 'tests': 8}}, 9))
        self.assertFalse(common.accepted({'exitCode': None, 'error': 'test timeout'}, 9))

    def test_memory_hook_preserves_case_on_posix(self):
        script = v.memory_script(Path.cwd(), {v.REL: 'export const fixture=1;'}, HERE / 'reviewed-editor-bom.test.mjs')
        self.assertIn("process.platform==='win32'?decoded.toLowerCase():decoded", script)
        self.assertIn('hits!==1', script)
        self.assertIn('registerHooks', script)
        self.assertNotIn('writeFile', script)

    def test_bad_map_or_hunk_reports_nonzero_and_prefix_hash(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root); prefix = p / 'prefix'
            package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True)
            package.write_text(json.dumps({'version':'0.2.3-alpha.2'}))
            node = p / 'node'; node.touch(); report = p / 'report.json'
            argv = ['--prefix',str(prefix),'--node',str(node),'--report',str(report),'--work-dir',str(p/'work')]
            with patch.object(v, 'load', side_effect=[common, unittest.mock.Mock(load_rtbuild=unittest.mock.Mock(side_effect=ValueError('bad hunk')))]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(v.main(argv), 1)
            doc=json.loads(report.read_text())
            self.assertFalse(doc['passed']); self.assertTrue(doc['prefixUnchanged'])
            self.assertEqual(doc['prefixBeforeSha256'],doc['prefixAfterSha256'])


if __name__ == '__main__': unittest.main(verbosity=2)
