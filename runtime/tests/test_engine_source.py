#!/usr/bin/env python3
"""Source input integrity and source-prefix admission tests; no npm/network required."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('engine_source', Path(__file__).resolve().parents[1] / 'lib/engine_source.py')
engine = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(engine)


class SourceInputs(unittest.TestCase):
    def test_build_generated_import_smoke_passes_node_syntax_check(self):
        node = shutil.which('node')
        self.assertIsNotNone(node, 'Node is required to check the generated build script')
        with tempfile.TemporaryDirectory() as directory:
            script = engine.write_import_smoke(Path(directory))
            result = subprocess.run([node, '--check', str(script)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(script.read_bytes().endswith(b'\n'))
            self.assertFalse(script.read_bytes().endswith(b'\\n'))

    def test_vendored_snapshot_and_package_migrations(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            manifest = engine.unpack(source)
            self.assertEqual(manifest['version'], '0.2.3-alpha.2')
            self.assertIn('Copyright (c) 2026 DeepSeek', (source / 'LICENSE').read_text())
            report = engine.assess(source)
            self.assertEqual(len(report['patches']), 266)
            moved = {package for row in report['patches'] for package in row.get('missingPackages', [])}
            self.assertEqual(moved, {'@deepseek-ai/dsh-office-to-pdf', '@deepseek-ai/dsh-experimental-agent-team'})
            self.assertFalse(report['builtReplay'])
            self.assertFalse(any(row['status'] == 'replays-unpinned' for row in report['patches']))

    def test_source_prefix_requires_matching_cpu_and_unchanged_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, prefix = root / 'source', root / 'prefix'
            source.mkdir()
            prefix.mkdir()
            engine.write_json(source / 'source.json', {'sha256': 'archive'})
            (prefix / 'input.js').write_text('export {};\n')
            receipt = {'version': '0.2.3-alpha.2', 'sourceSha256': 'archive', 'platform': 'linux',
                       'cpu': 'x64', 'treeSha256': engine.tree_digest(prefix)}
            engine.write_json(prefix / 'source-build.json', receipt)
            with patch.object(engine, 'SOURCE', source):
                engine.verify_prefix(prefix, '0.2.3-alpha.2', 'x64')
                with self.assertRaisesRegex(ValueError, 'CPU'):
                    engine.verify_prefix(prefix, '0.2.3-alpha.2', 'arm64')
                (prefix / 'input.js').write_text('changed')
                with self.assertRaisesRegex(ValueError, 'changed'):
                    engine.verify_prefix(prefix, '0.2.3-alpha.2', 'x64')

    def test_missing_or_corrupt_part_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            part = root / 'input.part01'
            engine.write_json(root / 'source.json', {'parts': [{'file': part.name, 'size': 3, 'sha256': 'bad'}]})
            with patch.object(engine, 'SOURCE', root):
                with self.assertRaises(FileNotFoundError):
                    engine.unpack(root / 'out')
                part.write_bytes(b'bad')
                with self.assertRaisesRegex(ValueError, 'part differs'):
                    engine.unpack(root / 'out')

    def test_node_floor_rejects_current_mobile_hosts(self):
        for version in ('24.22.1', '24.22.2', '25.0.0', '26.12.1'):
            self.assertFalse(engine.supported_node(version), version)
        for version in ('24.22.3', '24.23.0', '26.13.1', '27.0.0'):
            self.assertTrue(engine.supported_node(version), version)

    def test_snapshot_is_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source'
            source.mkdir()
            (source / 'LICENSE').write_text('MIT\n')
            (source / 'node_modules').mkdir()
            (source / 'node_modules/cache').write_text('not input')
            for name in ('one.gz', 'two.gz'):
                engine.snapshot(source, root / name)
            self.assertEqual(engine.sha(root / 'one.gz'), engine.sha(root / 'two.gz'))


if __name__ == '__main__':
    unittest.main()
