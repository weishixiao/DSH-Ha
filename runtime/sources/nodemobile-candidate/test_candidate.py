#!/usr/bin/env python3
"""Small candidate gate tests, without downloading or compiling Node."""
import importlib.util
import json
from pathlib import Path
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
        self.assertEqual(pin['node']['sha256'], '4690edccae352134bbe31d844b37898f2a28b2c3d67901d0112fb6c4996d556a')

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
