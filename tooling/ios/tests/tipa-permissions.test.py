import importlib.util
import plistlib
import tempfile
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
        # The App connects to the root helper outside its container. Keep the
        # real platform entitlement and its boolean type through identity resolution.
        self.assertIs(actual.get('platform-application'), True)
        self.assertNotIn('com.apple.developer.platform-application', actual)
        policy = plistlib.loads(signer.POLICY.read_bytes())
        self.assertNotIn('task_for_pid-allow', policy)
        self.assertNotIn('com.apple.private.tcc.manager', policy)
    def test_archive_runtime_group_matches_each_signed_consumer(self):
        old_group = 'io.github.weishixiao.dshha.companion-widget'
        expected_group = 'TROLLTROLL.io.github.weishixiao.dshha.companion-widget'
        main_entitlements = signer.resolved(ROOT / 'app/ios/Runner/Runner.entitlements', 'io.github.weishixiao.dshha')
        widget_entitlements = signer.resolved(ROOT / 'app/ios/CompanionWidget/CompanionWidget.entitlements',
                                             'io.github.weishixiao.dshha.companion-widget')
        for entitlements in (main_entitlements, widget_entitlements):
            with self.assertRaises(ValueError):
                signer.validate_companion_group({'DSHCompanionAccessGroup': old_group}, entitlements)
        with tempfile.TemporaryDirectory() as temporary:
            for product, entitlements in [('Runner.app', main_entitlements), ('CompanionWidget.appex', widget_entitlements)]:
                root = Path(temporary) / product
                root.mkdir()
                original = {'DSHCompanionAccessGroup': old_group, 'CFBundleExecutable': 'unchanged'}
                (root / 'Info.plist').write_bytes(plistlib.dumps(original))
                signer.align_companion_group(root)
                actual = plistlib.loads((root / 'Info.plist').read_bytes())
                self.assertEqual(actual['DSHCompanionAccessGroup'], expected_group)
                self.assertEqual(actual['CFBundleExecutable'], 'unchanged')
                self.assertEqual(signer.validate_companion_group(actual, entitlements), expected_group)
                with self.assertRaises(ValueError):
                    signer.validate_companion_group(actual, {'keychain-access-groups': [old_group]})


if __name__ == '__main__':
    unittest.main()
