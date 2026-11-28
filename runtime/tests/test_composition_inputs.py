#!/usr/bin/env python3
"""check-composition-inputs.py names the composition inputs still bound to an old version."""
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[1] / 'runtime/sources/deepseek-harness/patches-alpha2/check-composition-inputs.py'
VERSION = '0.2.3-alpha.2'
NODE = '26.13.1'


def load():
    spec = importlib.util.spec_from_file_location('check_composition_inputs', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding='utf-8')


class CompositionInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = load()

    def repo(self, root, *, dsh_version=VERSION, node=NODE, pins_version=VERSION, lock=True):
        write(root / 'runtime/ohos/package/composition.json',
              {'schema': 1, 'target': 'ohos', 'dshVersion': dsh_version, 'nodeVersion': node})
        write(root / 'runtime/patches/pins.json',
              {'patches': {'a.diff': {pins_version: {'x': {'before': '1', 'after': '2'}}},
                           'b.diff': {pins_version: {'y': {'before': '1', 'after': '2'}}}},
               'targetSets': {'ohos': ['a.diff', 'b.diff']}})
        if lock:
            write(root / 'runtime/locks' / ('dsh-' + VERSION) / 'package.json', {'name': 'x'})
            write(root / 'runtime/locks' / ('dsh-' + VERSION) / 'package-lock.json', {'lockfileVersion': 3})
            write(root / 'runtime/ohos/process/package-lock.json', {'lockfileVersion': 3})
        return root

    def prefix(self, root, *, version=VERSION):
        write(root / 'source-build.json', {'version': version})
        write(root / 'node_modules/@deepseek-ai/dsh/package.json',
              {'name': '@deepseek-ai/dsh', 'version': version, 'engines': {'node': '^24.22.3 || >=26.13.1'}})
        write(root / 'node_modules/undici/package.json', {'name': 'undici', 'version': '8.12.4'})
        return root

    def test_matching_inputs_have_no_blocker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rows = self.check.check(self.repo(root / 'repo'), self.prefix(root / 'prefix'), VERSION, NODE)
            self.assertEqual([row for row in rows if row['status'] in ('stale', 'missing')], [])
            self.assertIn('8.12.4', [row.get('value') for row in rows])

    def test_old_contract_lock_and_pins_are_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self.repo(root / 'repo', dsh_version='0.2.2-rc.1', node='24.22.1',
                             pins_version='0.2.2-rc.1', lock=False)
            rows = self.check.check(repo, self.prefix(root / 'prefix'), VERSION, NODE)
            blocked = {row['input'] for row in rows if row['status'] in ('stale', 'missing')}
            self.assertIn('composition.dshVersion', blocked)
            self.assertIn('composition.nodeVersion', blocked)
            self.assertIn('locks.dsh-' + VERSION, blocked)
            self.assertIn('pins.ohos.' + VERSION, blocked)

    def test_cli_exit_status_tracks_blockers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self.repo(root / 'repo')
            prefix = self.prefix(root / 'prefix')
            report = root / 'report.json'
            clean = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), '--repo', str(repo),
                                    '--prefix', str(prefix), '--version', VERSION,
                                    '--node-version', NODE, '--report', str(report)],
                                   capture_output=True, text=True)
            self.assertEqual(clean.returncode, 0, clean.stderr)
            self.assertEqual(json.loads(clean.stdout), json.loads(report.read_text())['summary'])
            write(repo / 'runtime/ohos/package/composition.json',
                  {'schema': 1, 'target': 'ohos', 'dshVersion': '0.2.2-rc.1', 'nodeVersion': '24.22.1'})
            blocked = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), '--repo', str(repo),
                                      '--prefix', str(prefix), '--version', VERSION,
                                      '--node-version', NODE], capture_output=True, text=True)
            self.assertEqual(blocked.returncode, 1)
            self.assertIn('composition.dshVersion', blocked.stderr)


if __name__ == '__main__':
    unittest.main()
