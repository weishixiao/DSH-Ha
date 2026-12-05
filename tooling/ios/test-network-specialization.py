#!/usr/bin/env python3
"""Exercise iOS diagnostics against the actual shared network bootstrap."""
import importlib.util
from pathlib import Path
import unittest

REPO = Path(__file__).resolve().parents[2]


class NetworkSpecialization(unittest.TestCase):
    def test_current_bootstrap_specializes_without_changing_version_gates(self):
        path = REPO / 'tooling/ios/specialize-runtime.py'
        spec = importlib.util.spec_from_file_location('ios_specialization', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        name = 'runtime/ohos/net/bootstrap.mjs'
        source = (REPO / name).read_bytes()
        result = module.diagnostics_for_ios(name, source)
        self.assertIn(b'iOS network bootstrap requires a locked DSH entry:', result)
        self.assertNotIn(b'OHOS network bootstrap requires', result)
        self.assertIn(b'0.2.3-alpha.2', result)
        self.assertIn(b'8.12.4', result)
        self.assertIn(b'ERR_OHOS_NET_DSH_ENTRY', result)
        self.assertEqual((REPO / name).read_bytes(), source)


if __name__ == '__main__':
    unittest.main()
