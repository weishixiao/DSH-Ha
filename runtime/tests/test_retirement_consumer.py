#!/usr/bin/env python3
"""Private pure retirement consumer contract tests; no prefix or registry writes."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch, Mock
import json
ROOT = Path(__file__).resolve().parents[2]

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module

consumer = load('consumer', ROOT / 'runtime/lib/engine_retirement_consumer.py')
rt = load('retirement_rt', ROOT / 'runtime/lib/rtbuild.py')

class Consumer(unittest.TestCase):
    def fixtures(self):
        document = {'identity': {'version': 'alpha2', 'prefixTreeSha256': 'tree'}, 'retirements': [
            {'patch': 'fs.diff', 'status': 'upstream-satisfied'},
            {'patch': 'team.diff', 'status': 'pending-manual-review'}]}
        verified = {'fs.diff': {'verified': True}, 'team.diff': {'verified': False}}
        return document, verified

    def test_only_verified_removed_pending_retained(self):
        d, v = self.fixtures()
        names, binding = consumer.select(['first.diff', 'fs.diff', 'team.diff'], d, v, 'registry')
        self.assertEqual(names, ['first.diff', 'team.diff'])
        self.assertEqual(binding['consumed'], ['fs.diff'])
        self.assertEqual(binding['pending'], ['team.diff'])

    def test_pending_cannot_be_hidden_by_target_sets(self):
        d, v = self.fixtures()
        with self.assertRaises(ValueError): consumer.select(['fs.diff'], d, v, 'registry')

    def test_verified_flag_alone_cannot_retire_pending(self):
        d, v = self.fixtures(); v['team.diff']['verified'] = True
        with self.assertRaises(ValueError): consumer.select(['fs.diff','team.diff'], d, v, 'registry')

    def test_registry_rows_must_match_validation(self):
        d, v = self.fixtures(); v.pop('team.diff')
        with self.assertRaises(ValueError): consumer.select(['fs.diff','team.diff'], d, v, 'registry')

    def test_no_options_preserves_old_selection(self):
        self.assertEqual(consumer.consume(['old.diff'], 'old'), (['old.diff'], None))
        with self.assertRaises(ValueError): consumer.consume([], 'alpha2', 'registry', None)

    def test_consumption_calls_schema_validator_with_pristine(self):
        d, v = self.fixtures()
        module = Mock(LOCK_VERSION='alpha2')
        module.validate_retirement.return_value = v
        spec = Mock()
        with patch.object(consumer.Path, 'resolve', lambda path, **kw: path), \
             patch.object(consumer.Path, 'read_bytes', return_value=json.dumps(d).encode()), \
             patch.object(consumer.importlib.util, 'spec_from_file_location', return_value=spec), \
             patch.object(consumer.importlib.util, 'module_from_spec', return_value=module):
            names, binding = consumer.consume(['fs.diff','team.diff'], 'alpha2',
                Path(ROOT.anchor) / 'registry.json', Path(ROOT.anchor) / 'pristine', ROOT)
        module.validate_retirement.assert_called_once_with(d, Path(ROOT.anchor) / 'pristine', ROOT)
        self.assertEqual(names, ['team.diff'])
        self.assertEqual(binding['pending'], ['team.diff'])

    def test_stale_evidence_rejection_propagates(self):
        d, _ = self.fixtures()
        module = Mock(LOCK_VERSION='alpha2')
        module.validate_retirement.side_effect = ValueError('identity differs')
        with patch.object(consumer.Path, 'resolve', lambda path, **kw: path), \
             patch.object(consumer.Path, 'read_bytes', return_value=json.dumps(d).encode()), \
             patch.object(consumer.importlib.util, 'spec_from_file_location', return_value=Mock()), \
             patch.object(consumer.importlib.util, 'module_from_spec', return_value=module):
            with self.assertRaisesRegex(ValueError, 'identity differs'):
                consumer.consume(['fs.diff','team.diff'], 'alpha2',
                    Path(ROOT.anchor) / 'registry.json', Path(ROOT.anchor) / 'pristine', ROOT)

    def test_compose_gate_revalidates_binding_and_selected_set(self):
        compose = load('private_compose_retirement', ROOT / 'runtime/ohos/package/compose-runtime.py')
        names = ['team.diff', 'ohos-hap-native-libraries.diff', 'zzzzzzzzzzzz-ohos-composition.diff']
        pins = {'patches': {n: {'alpha2': {}} for n in names}}
        report = {'target': 'ohos', 'dshVersion': 'alpha2', 'inputSha256': 'bound', 'selected': names}
        module = Mock()
        module.select_dsh_patches.return_value = (names + ['fs.diff'], [])
        binding = {'registrySha256': 'verified-registry', 'pending': ['team.diff'], 'consumed': ['fs.diff']}
        module.retirement_selection.return_value = (names, binding)
        module.dsh_patch_inputs.return_value = ({}, 'bound')
        def text(path, *args, **kw):
            return json.dumps(pins if path.name == 'pins.json' else report)
        with patch.object(compose.Path, 'read_text', text), \
             patch.object(compose.importlib.util, 'spec_from_file_location', return_value=Mock()), \
             patch.object(compose.importlib.util, 'module_from_spec', return_value=module):
            self.assertEqual(compose.check_patches(ROOT, ROOT / 'application', ROOT / 'report.json',
                'alpha2', ROOT / 'registry.json', ROOT / 'pristine'), 'bound')
            module.retirement_selection.assert_called_once_with(names + ['fs.diff'], 'alpha2', ROOT / 'registry.json', ROOT / 'pristine')
            self.assertIs(module.dsh_patch_inputs.call_args.args[-1], binding)
            report['selected'] = [n for n in names if n != 'team.diff']
            with self.assertRaisesRegex(ValueError, 'selected set'):
                compose.check_patches(ROOT, ROOT / 'application', ROOT / 'report.json', 'alpha2')
            report['selected'] = names
            report['inputSha256'] = 'old-unbound-report'
            with self.assertRaisesRegex(ValueError, 'current actual'):
                compose.check_patches(ROOT, ROOT / 'application', ROOT / 'report.json', 'alpha2')

    def test_input_hash_binds_registry_and_pending(self):
        pins = {'patches': {'team.diff': {'alpha2': {}}}}
        d, v = self.fixtures(); names,binding=consumer.select(['fs.diff','team.diff'],d,v,'one')
        # No patch I/O for empty names: exercise the identity serializer directly.
        _, a = rt.dsh_patch_inputs({'patches':{}}, '.', [], 'ohos', 'alpha2', binding)
        _, b = rt.dsh_patch_inputs({'patches':{}}, '.', [], 'ohos', 'alpha2', {**binding,'registrySha256':'two'})
        self.assertNotEqual(a,b)
        _, c = rt.dsh_patch_inputs({'patches':{}}, '.', [], 'ohos', 'alpha2')
        _, e = rt.dsh_patch_inputs({'patches':{}}, '.', [], 'ohos', 'alpha2', None)
        self.assertEqual(c,e)

if __name__ == '__main__': unittest.main(verbosity=2)
