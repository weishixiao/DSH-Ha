"""Version-specific patch source selection and formal contract defaults."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('rtbuild', ROOT / 'runtime/lib/rtbuild.py')
rtbuild = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rtbuild)


class VersionSourceSelection(unittest.TestCase):
    def test_default_and_version_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / 'repo' / 'runtime' / 'patches'
            base.mkdir(parents=True)
            original = base / 'original.diff'
            original.write_text('--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n', encoding='utf-8')
            replacement = Path(directory) / 'repo' / 'sources' / 'p.diff'
            replacement.parent.mkdir(parents=True)
            replacement.write_text('replacement', encoding='utf-8')
            pins = {'patchSources': {'0.2.3-alpha.2': {'p.diff': {
                'path': 'sources/p.diff', 'sha256': __import__('hashlib').sha256(b'replacement').hexdigest()}}}}
            self.assertEqual(rtbuild.patch_source_path(pins, str(base), 'p.diff', '0.2.3-alpha.2').read_text(), 'replacement')
            self.assertEqual(Path(rtbuild.patch_source_path(pins, str(base), 'original.diff', '0.2.3-alpha.2')), original)
            self.assertEqual(Path(rtbuild.patch_source_path(pins, str(base), 'p.diff', '0.2.2-rc.1')), original.parent / 'p.diff')

    def test_bad_source_mapping_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / 'repo' / 'runtime' / 'patches'
            base.mkdir(parents=True)
            replacement = Path(directory) / 'repo' / 'sources' / 'p.diff'
            replacement.parent.mkdir(parents=True)
            replacement.write_text('replacement', encoding='utf-8')
            cases = [
                ('missing', {'path': 'sources/missing.diff', 'sha256': 'a'}, 'missing'),
                ('escape', {'path': '../x', 'sha256': 'a'}, 'Unsafe'),
                ('changed', {'path': 'sources/p.diff', 'sha256': 'b'}, 'changed'),
            ]
            for name, value, expected in cases:
                pins = {'patchSources': {'0.2.3-alpha.2': {'p.diff': value}}}
                with self.assertRaisesRegex(ValueError, expected):
                    rtbuild.patch_source_path(pins, str(base), 'p.diff', '0.2.3-alpha.2')

    def test_formal_contract_binds_patch_pins_and_retirement(self):
        contract = json.loads((ROOT / 'runtime/ohos/package/composition-alpha2.json').read_text(encoding='utf-8'))
        self.assertEqual(contract['dshVersion'], '0.2.3-alpha.2')
        self.assertEqual(contract['nodeVersion'], '24.22.3')
        self.assertIn('--bin-links=false', contract['installation']['arguments'])
        self.assertEqual(contract['patchPins'], 'runtime/patches/pins-alpha2.json')
        self.assertNotIn('retirementRegistry', contract)
        pins = json.loads((ROOT / 'runtime/patches/pins-alpha2.json').read_text(encoding='utf-8'))
        self.assertEqual(len(pins['patchSources']['0.2.3-alpha.2']), 104)
        prompt = 'zzzzzzzzz-prompt-admission.diff'
        source = rtbuild.patch_source_path(pins, str(ROOT / 'runtime/patches'), prompt, '0.2.3-alpha.2')
        self.assertEqual(Path(source).name, 'prompt-admission-alpha2.diff')
        self.assertIn('this.hasPromptRequest(agent.session, request.requestId)', Path(source).read_text(encoding='utf-8'))
        original = Path(rtbuild.patch_source_path(pins, str(ROOT / 'runtime/patches'), prompt, '0.2.2-rc.1'))
        self.assertEqual(__import__('hashlib').sha256(original.read_bytes().replace(b'\r\n', b'\n')).hexdigest(),
                         '0c18535ab602c98c332431c07a50271207dc54b9bc77445b9f0157e4e266e2d9')
        self.assertEqual(len(pins['patches']), 266)
        self.assertEqual(len(pins['targetSets']['ohos']), 266)


if __name__ == '__main__':
    unittest.main()
