import importlib.util
import plistlib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('sign_tipa', ROOT / 'tooling/ios/sign-tipa.py')
signer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(signer)


class TipaPermissions(unittest.TestCase):
    def test_real_permission_names_and_types(self):
        policy = plistlib.loads(signer.POLICY.read_bytes())
        signer.validate(policy, {'platform-application': True,
                                'com.apple.private.security.container-required': False})
        with self.assertRaisesRegex(ValueError, 'platform-application'):
            signer.validate({'com.apple.developer.platform-application': True}, {'platform-application': True})
        with self.assertRaises(ValueError):
            signer.validate({'platform-application': 1}, {'platform-application': True})
        with self.assertRaises(ValueError):
            signer.validate({'platform-application': False}, {'platform-application': True})

    def test_identity_placeholders_are_resolved(self):
        actual = signer.resolved(ROOT / 'app/ios/Runner/Runner.entitlements', 'io.github.weishixiao.dshha')
        self.assertIn('TROLLTROLL.io.github.weishixiao.dshha', actual['keychain-access-groups'])
        self.assertNotIn('$(', str(actual))
        self.assertNotIn('platform-application', actual)
        self.assertNotIn('com.apple.developer.platform-application', actual)
        policy = plistlib.loads(signer.POLICY.read_bytes())
        self.assertNotIn('task_for_pid-allow', policy)
        self.assertNotIn('com.apple.private.tcc.manager', policy)


if __name__ == '__main__':
    unittest.main()
