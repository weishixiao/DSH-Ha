#!/usr/bin/env python3
"""Small candidate gate tests, without downloading or compiling Node."""
import importlib.util
import os
import json
import tarfile
import posixpath
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('candidate', HERE / 'build.py')
candidate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(candidate)


class Candidate(unittest.TestCase):
    def test_pinned_real_sources_and_version(self):
        pin = json.loads((HERE / 'source.json').read_text())
        self.assertEqual(pin['nodeVersion'], '24.22.3')
        self.assertIn(pin['recipeCommit'], pin['recipe']['url'])
        self.assertEqual(pin['node']['sha256'], 'ff9f246c088edbe925e569cf7d686011c94633dc7a606c9f265bd292ccb2dcff')
        self.assertIn(pin['node']['commit'], pin['node']['url'])
        self.assertEqual(pin['node']['format'], 'complete-git-tracked-source')

    def test_incomplete_dist_source_fails_before_patch_application(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'README.md').write_text('dist source')
            with self.assertRaisesRegex(ValueError, 'missing .gitignore'):
                candidate.validate_source(root)

    def test_indexed_patch_checks_missing_preimage_in_isolated_repository(self):
        git = shutil.which('git')
        self.assertIsNotNone(git, 'Git is required for patch input verification')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate.run([git, 'init', '--quiet'], root)
            candidate.run([git, 'config', 'core.autocrlf', 'false'], root)
            diff = root / 'change.patch'
            diff.write_text('diff --git a/.gitignore b/.gitignore\n--- a/.gitignore\n+++ b/.gitignore\n@@ -1 +1,2 @@\n old\n+mobile\n', encoding='utf-8', newline='\n')
            with self.assertRaises(subprocess.CalledProcessError):
                candidate.run([git, 'apply', '--check', '--index', diff], root)
            (root / '.gitignore').write_text('old\n', newline='\n')
            candidate.run([git, 'add', '-f', '--', '.gitignore'], root)
            candidate.run([git, 'apply', '--check', '--index', diff], root)
            candidate.run([git, 'apply', '--index', diff], root)
            self.assertEqual((root / '.gitignore').read_text(), 'old\nmobile\n')

    def test_extraction_normalizes_symlink_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            member = tarfile.TarInfo('root/link')
            member.type = tarfile.SYMTYPE
            member.linkname = '../LICENSES/'
            filtered = candidate.source_archive_filter(member, str(root))
            self.assertEqual(filtered.linkname.replace('\\', '/'), posixpath.normpath(member.linkname))
            # Older Python data filters retain the original trailing slash.
            with patch.object(candidate.tarfile, 'data_filter', side_effect=lambda entry, dest: entry):
                retained = candidate.source_archive_filter(member, str(root))
                self.assertEqual(retained.linkname, '../LICENSES')
                hardlink = member.replace()
                hardlink.type = tarfile.LNKTYPE
                self.assertEqual(candidate.source_archive_filter(hardlink, str(root)).linkname, '../LICENSES/')
            if os.name != 'nt':
                archive = root / 'source.tar.gz'
                with tarfile.open(archive, 'w:gz') as bundle:
                    bundle.addfile(member)
                extracted = candidate.extract(archive, root / 'out')
                self.assertEqual(os.readlink(extracted / 'link'), '../LICENSES')

    def test_archive_filter_rejects_symlink_outside_source(self):
        with tempfile.TemporaryDirectory() as directory:
            member = tarfile.TarInfo('root/link')
            member.type = tarfile.SYMTYPE
            member.linkname = '../../../outside/'
            with self.assertRaises(tarfile.LinkOutsideDestinationError):
                candidate.source_archive_filter(member, directory)

    def test_git_attributes_clean_batch_crlf_before_indexing(self):
        git = shutil.which('git')
        self.assertIsNotNone(git)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate.run([git, 'init', '--quiet'], root)
            candidate.run([git, 'config', 'core.autocrlf', 'false'], root)
            (root / '.gitattributes').write_bytes(b'vcbuild.bat text eol=crlf\n')
            (root / 'vcbuild.bat').write_bytes(b'first\r\nsecond\r\n')
            candidate.run([git, 'add', '--', '.gitattributes', 'vcbuild.bat'], root)
            indexed = subprocess.check_output([git, 'show', ':vcbuild.bat'], cwd=root)
            self.assertEqual(indexed, b'first\nsecond\n')
            self.assertEqual((root / 'vcbuild.bat').read_bytes(), b'first\r\nsecond\r\n')

    def test_manifest_exports_real_index_modes_and_ids(self):
        git = shutil.which('git')
        self.assertIsNotNone(git)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate.run([git, 'init', '--quiet'], root)
            candidate.run([git, 'config', 'core.autocrlf', 'false'], root)
            name = 'file with spaces.txt'
            (root / name).write_text('payload\n', newline='\n')
            candidate.run([git, 'add', '--', name], root)
            output = root / 'manifest.json'
            rows = candidate.write_tree_manifest(root, output, git)
            self.assertEqual(rows, json.loads(output.read_text()))
            self.assertEqual(rows[0]['path'], name)
            self.assertEqual(rows[0]['mode'], '100644')
            self.assertEqual(len(rows[0]['oid']), 40)
            self.assertEqual(set(rows[0]), {'path', 'mode', 'oid'})

    def test_git_configuration_reports_only_tree_settings(self):
        git = shutil.which('git')
        self.assertIsNotNone(git)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate.run([git, 'init', '--quiet'], root)
            candidate.run([git, 'config', 'core.autocrlf', 'false'], root)
            candidate.run([git, 'config', 'core.filemode', 'true'], root)
            values = candidate.git_source_configuration(root, git)
            self.assertEqual(values['core.autocrlf'], 'false')
            self.assertEqual(values['core.filemode'], 'true')
            self.assertEqual(set(values), {'core.autocrlf', 'core.filemode', 'core.ignorecase',
                                           'core.precomposeunicode', 'core.symlinks', 'core.eol'})

    def test_tree_gate_requires_exact_reviewed_hash(self):
        with patch.object(candidate, 'run', return_value='a' * 40):
            for expected in (None, 'b' * 40):
                with self.assertRaisesRegex(ValueError, 'not reviewed'):
                    candidate.verify_tree(Path('source'), {'expectedTree': expected}, 'git')
            self.assertEqual(candidate.verify_tree(Path('source'), {'expectedTree': 'a' * 40}, 'git'), 'a' * 40)

    def test_download_rejects_corrupt_cached_input(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.tar.gz'
            path.write_bytes(b'corrupt')
            with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                candidate.download({'url': 'https://example.invalid/', 'sha256': '0' * 64}, path)


if __name__ == '__main__':
    unittest.main()
