"""Independent shared contracts route real source inputs without changing defaults."""
import importlib.util
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / 'runtime/ohos/package'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prepare = load('test_override_prepare', PACKAGE / 'prepare-inputs.py')
compose = load('test_override_compose', PACKAGE / 'compose-runtime.py')


class ContractOverride(unittest.TestCase):
    def contract(self, root):
        contract = json.loads((PACKAGE / 'composition.json').read_text(encoding='utf-8'))
        contract.update(dshVersion='0.2.3-alpha.2', nodeVersion='24.22.3')
        contract['dshLockSha256'] = prepare.digest((REPO / 'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json').read_bytes())
        path = root / 'ios-shared-contract.json'
        path.write_bytes(prepare.encoded(contract))
        return path, contract

    def prepared(self, root, contract=None):
        config = prepare.load_contract(contract)[1]
        output = root / 'prepared'
        args = SimpleNamespace(target='ohos', node=Path('/fixture/node'), npm=Path('/fixture/npm'),
                               cache=root / 'cache', offline=True, out=output, contract=contract)
        commands = []
        def run(command, **kwargs):
            commands.append(command)
            if command[1:] == ['--version']:
                version = 'v' + config['nodeVersion'] if command[0] == str(args.node) else config['installation']['npmVersion']
                return SimpleNamespace(returncode=0, stdout=version, stderr='')
            if 'ci' in command:
                (Path(kwargs['cwd']) / 'node_modules').mkdir()
            return SimpleNamespace(returncode=0, stdout='', stderr='')
        with patch.object(prepare.subprocess, 'run', side_effect=run):
            prepare.prepare(args)
        return output, commands

    def test_default_contract_identity_and_versions_are_unchanged(self):
        before = (PACKAGE / 'composition.json').read_bytes()
        path, config = prepare.load_contract()
        self.assertEqual(path, (PACKAGE / 'composition.json').resolve())
        self.assertEqual((config['dshVersion'], config['nodeVersion']), ('0.2.2-rc.1', '24.22.1'))
        with tempfile.TemporaryDirectory() as temporary:
            out, commands = self.prepared(Path(temporary))
            self.assertEqual((out / 'dsh/package-lock.json').read_bytes(),
                             (REPO / 'runtime/locks/dsh-0.2.2-rc.1/package-lock.json').read_bytes())
            legacy_receipt = {'schema': 1, 'nodeVersion': config['nodeVersion'],
                              'installation': config['installation'],
                              'files': {name: prepare.prefix_files(out / name) for name in ('dsh', 'process', 'bridge')}}
            self.assertEqual((out / 'prepared-inputs.json').read_bytes(), prepare.encoded(legacy_receipt))
            self.assertNotIn('compositionSha256', json.loads((out / 'prepared-inputs.json').read_bytes()))
            self.assertIn('--dsh-version', commands[-1])
            self.assertIn('0.2.2-rc.1', commands[-1])
        self.assertEqual((PACKAGE / 'composition.json').read_bytes(), before)

    def test_override_selects_alpha2_lock_node_and_same_formal_patch_target(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            contract, config = self.contract(root)
            out, commands = self.prepared(root, contract)
            self.assertEqual((out / 'dsh/package-lock.json').read_bytes(),
                             (REPO / 'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json').read_bytes())
            self.assertIn('0.2.3-alpha.2', commands[-1])
            self.assertEqual(commands[-1][commands[-1].index('--target') + 1], 'ohos')
            self.assertNotIn('--record', commands[-1])
            receipt = out / 'prepared-inputs.json'
            self.assertEqual(json.loads(receipt.read_bytes())['compositionSha256'], prepare.digest(contract.read_bytes()))
            prepare.verify_inputs(receipt, config, out / 'dsh', out / 'process', contract)
            contract.write_bytes(contract.read_bytes() + b'\n')
            with self.assertRaisesRegex(ValueError, 'contract differs'):
                prepare.verify_inputs(receipt, config, out / 'dsh', out / 'process', contract)

    def test_node_identity_creation_needs_no_prior_generated_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            staging = root / 'stage'
            payload = compose.Composer(root / 'payload')
            compose.compose_node_identity(payload, REPO, staging, '24.22.3', True)
            self.assertEqual((staging / 'generated/node-version.json').read_bytes(), compose.json_bytes('24.22.3'))
            self.assertEqual((payload.files / 'runtime/ohos/node-version.json').read_bytes(), compose.json_bytes('24.22.3'))
            default = compose.Composer(root / 'default')
            compose.compose_node_identity(default, REPO, root / 'unused', '24.22.1', False)
            self.assertFalse((root / 'unused').exists())
            self.assertEqual((default.files / 'runtime/ohos/node-version.json').read_bytes(),
                             (REPO / 'runtime/ohos/node-version.json').read_bytes())

    def test_shared_stage_still_requires_ohos_and_safe_version_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            path, config = self.contract(Path(temporary))
            for value in ('../escape', 'x/y', 'x\\y'):
                config['dshVersion'] = value
                path.write_bytes(prepare.encoded(config))
                with self.assertRaisesRegex(ValueError, 'Invalid contract version'):
                    prepare.load_contract(path)
            config['dshVersion'] = '0.2.3-alpha.2'
            config['target'] = 'ios'
            path.write_bytes(prepare.encoded(config))
            with self.assertRaisesRegex(ValueError, 'target/schema'):
                prepare.load_contract(path)

    def test_composer_routes_override_to_exact_locks_receipt_and_patch_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            contract, config = self.contract(root)
            out, _ = self.prepared(root, contract)
            args = SimpleNamespace(target='ohos', contract=contract, dsh_prefix=out / 'dsh',
                process_prefix=out / 'process', prepared_inputs=out / 'prepared-inputs.json',
                target_report=out / 'target-report.json', out=root / 'composed')
            with patch.object(compose, 'required_entries', return_value=[]), \
                 patch.object(compose, 'checked_lock', return_value=[]) as locks, \
                 patch.object(compose, 'check_patches', side_effect=ValueError('formal pins still required')) as gate:
                with self.assertRaisesRegex(ValueError, 'formal pins still required'):
                    compose.assemble(args)
                self.assertEqual(locks.call_args_list[0].args[1], config['dshLockSha256'])
                self.assertEqual(gate.call_args.args[-1], '0.2.3-alpha.2')
            self.assertFalse(args.out.exists())


if __name__ == '__main__':
    unittest.main()
