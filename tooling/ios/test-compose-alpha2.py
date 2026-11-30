#!/usr/bin/env python3
"""Alpha.2 iOS seam and publication tests; not a complete mobile runtime fixture."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


entry = load('alpha2_entry', HERE / 'compose-alpha2.py')
shared = load('alpha2_composer', ROOT / 'runtime/ohos/package/compose-runtime.py')
specializer = load('alpha2_specializer', HERE / 'specialize-runtime.py')


class Alpha2Composer(unittest.TestCase):
    def fixture(self, root):
        expanded = root / 'source'
        composer = shared.Composer(expanded / 'files')
        inputs = root / 'inputs'
        inputs.mkdir()
        for name, data in {
            'node_modules/@deepseek-ai/dsh/package.json': b'{"version":"0.2.3-alpha.2"}',
            'runtime/ohos/node-version.json': b'"24.22.3"',
            'runtime/ohos/preload.mjs': b'export {};\n',
        }.items():
            source = inputs / 'next'
            source.write_bytes(data)
            composer.add(source, inputs, 'fixture', name)
        manifest = {'schema': 1, 'runtimeVersion': 'shared-fixture',
                    'dshVersion': '0.2.3-alpha.2', 'nodeVersion': '24.22.3',
                    'files': sorted(composer.payload.values(), key=lambda row: row['path'])}
        (expanded / 'manifest.json').write_bytes(shared.json_bytes(manifest))
        return expanded, manifest

    def test_current_node24_source_validates(self):
        with tempfile.TemporaryDirectory() as temp:
            source, expected = self.fixture(Path(temp))
            self.assertEqual(entry.validate_source(source, shared), expected)

    def test_changed_member_and_unlisted_member_fail(self):
        with tempfile.TemporaryDirectory() as temp:
            source, _ = self.fixture(Path(temp))
            member = source / 'files/runtime/ohos/preload.mjs'
            member.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'hash/size'):
                entry.validate_source(source, shared)
        with tempfile.TemporaryDirectory() as temp:
            source, _ = self.fixture(Path(temp))
            (source / 'files/unlisted').write_bytes(b'extra')
            with self.assertRaisesRegex(ValueError, 'file set'):
                entry.validate_source(source, shared)

    def test_old_node_and_false_package_identity_fail(self):
        with tempfile.TemporaryDirectory() as temp:
            source, manifest = self.fixture(Path(temp))
            manifest['nodeVersion'] = '26.13.1'
            (source / 'manifest.json').write_bytes(shared.json_bytes(manifest))
            with self.assertRaisesRegex(ValueError, 'Node 24.22.3'):
                entry.validate_source(source, shared)
        with tempfile.TemporaryDirectory() as temp:
            source, manifest = self.fixture(Path(temp))
            member = source / 'files/node_modules/@deepseek-ai/dsh/package.json'
            member.write_bytes(b'{"version":"0.2.2-rc.1"}')
            row = next(row for row in manifest['files'] if row['path'].endswith('package.json'))
            row.update(size=member.stat().st_size, sha256=shared.digest(member.read_bytes()))
            (source / 'manifest.json').write_bytes(shared.json_bytes(manifest))
            with self.assertRaisesRegex(ValueError, 'package identity'):
                entry.validate_source(source, shared)

    def test_host_node_version_must_match_even_with_valid_member_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            source, manifest = self.fixture(Path(temp))
            member = source / 'files/runtime/ohos/node-version.json'
            member.write_bytes(b'"24.22.1"')
            row = next(row for row in manifest['files'] if row['path'].endswith('node-version.json'))
            row.update(size=member.stat().st_size, sha256=shared.digest(member.read_bytes()))
            (source / 'manifest.json').write_bytes(shared.json_bytes(manifest))
            with self.assertRaisesRegex(ValueError, 'host Node identity'):
                entry.validate_source(source, shared)

    def test_native_executable_disguised_as_text_fails_composer_staging(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, manifest = self.fixture(root)
            member = source / 'files/runtime/ohos/preload.mjs'
            member.write_bytes(b'MZfake executable')
            row = next(row for row in manifest['files'] if row['path'].endswith('preload.mjs'))
            row.update(size=member.stat().st_size, sha256=shared.digest(member.read_bytes()))
            (source / 'manifest.json').write_bytes(shared.json_bytes(manifest))
            dispatch = lambda name, path: shared if name.endswith('shared_composer') else SimpleNamespace(specialize=self.synthetic_specialize)
            with patch.object(entry, 'load', side_effect=dispatch):
                with self.assertRaisesRegex(ValueError, 'Unclassified executable'):
                    entry.compose(source, root / 'out', Path('node'), Path('tools'), Path('omissions'))
            self.assertFalse((root / 'out').exists())

    def test_office_retirement_is_alpha2_only_and_presence_is_error(self):
        with tempfile.TemporaryDirectory() as temp:
            files = Path(temp)
            manifest = {'dshVersion': '0.2.3-alpha.2', 'files': []}
            edits = specializer.diagnostic_edits_for_manifest(manifest, files)
            self.assertNotIn(specializer.REMOVED_ALPHA2_OFFICE, edits)
            self.assertEqual(len(edits), len(specializer.DIAGNOSTIC_EDITS) - 1)
            self.assertIn(specializer.REMOVED_ALPHA2_OFFICE, specializer.DIAGNOSTIC_EDITS)
            legacy = specializer.diagnostic_edits_for_manifest({'dshVersion': '0.2.2-rc.1', 'files': []}, files)
            self.assertEqual(legacy, specializer.DIAGNOSTIC_EDITS)
            manifest['files'] = [{'path': specializer.REMOVED_ALPHA2_OFFICE}]
            with self.assertRaisesRegex(ValueError, 'retired Office'):
                specializer.diagnostic_edits_for_manifest(manifest, files)

    def test_other_missing_diagnostics_remain_required(self):
        with tempfile.TemporaryDirectory() as temp:
            edits = specializer.diagnostic_edits_for_manifest({'dshVersion': '0.2.3-alpha.2', 'files': []}, Path(temp))
            self.assertIn(specializer.ATTACHMENTS, edits)
            self.assertIn('runtime/ohos/net/bootstrap.mjs', edits)

    def synthetic_specialize(self, source, out, composer):
        # Exercise real Composer input staging and ZIP32 roundtrip while replacing
        # only the large, not-yet-available fully patched mobile seam fixture.
        import shutil
        tree = out / 'expanded/dsh-runtime'
        shutil.copytree(source, tree)
        archive = composer.write_runtime_archive(tree, out / 'runtime.zip')
        (out / 'ios-report.json').write_bytes(composer.json_bytes({'archive': archive}))

    def test_audit_failure_publishes_nothing_and_preserves_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, _ = self.fixture(root)
            before = (source / 'manifest.json').read_bytes()
            out = root / 'result'
            dispatch = lambda name, path: shared if name.endswith('shared_composer') else SimpleNamespace(specialize=self.synthetic_specialize)
            with patch.object(entry, 'load', side_effect=dispatch), patch.object(entry.subprocess, 'run', return_value=SimpleNamespace(returncode=1, stdout='missing import', stderr='')):
                with self.assertRaisesRegex(ValueError, 'import audit failed'):
                    entry.compose(source, out, Path('node'), Path('tools'), Path('omissions'))
            self.assertFalse(out.exists())
            self.assertEqual(before, (source / 'manifest.json').read_bytes())

    def test_archive_and_audit_evidence_published_together(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, _ = self.fixture(root)
            out = root / 'result'
            def audit(command, **kwargs):
                self.assertIn('--experimental-import-meta-resolve', command)
                self.assertTrue(command[2].endswith('audit-imports.mjs'))
                Path(command[-1]).write_text('{"passed": true}', encoding='utf-8')
                return SimpleNamespace(returncode=0)
            dispatch = lambda name, path: shared if name.endswith('shared_composer') else SimpleNamespace(specialize=self.synthetic_specialize)
            with patch.object(entry, 'load', side_effect=dispatch), patch.object(entry.subprocess, 'run', side_effect=audit):
                result = entry.compose(source, out, Path('node'), Path('tools'), Path('omissions'))
            self.assertTrue(result['archive']['memberRoundTrip'])
            self.assertEqual(result['nodeVersion'], '24.22.3')
            with zipfile.ZipFile(out / 'runtime.zip') as archive:
                self.assertEqual(archive.namelist()[0], 'manifest.json')
            self.assertTrue((out / 'imports-report.json').is_file())
            self.assertTrue((out / 'input-files.json').is_file())


if __name__ == '__main__':
    unittest.main()
