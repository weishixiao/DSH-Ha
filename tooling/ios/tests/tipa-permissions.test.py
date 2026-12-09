import importlib.util
import json
import plistlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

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

    def test_each_process_has_its_own_trollstore_identity_and_permissions(self):
        sources = {'Runner': 'app/ios/Runner/Runner.entitlements', **signer.NESTED_SOURCES}
        for name, source in sources.items():
            identifier = 'example.custom.' + name
            actual = signer.resolved(ROOT / source, identifier)
            self.assertEqual(actual['application-identifier'], 'TROLLTROLL.' + identifier)
            self.assertEqual(actual['com.apple.developer.team-identifier'], 'TROLLTROLL')
            self.assertNotIn('$(', str(actual))
            if name != 'Runner':
                # Nested code uses its own policy, not the main app's broad policy.
                self.assertNotIn('com.apple.private.security.no-sandbox', actual)
            original = plistlib.loads((ROOT / source).read_bytes())
            if 'platform-application' in original:
                self.assertEqual(actual['platform-application'], original['platform-application'])

    def test_team_placeholders_and_unknown_placeholders(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / 'input.plist'
            source.write_bytes(plistlib.dumps({
                'application-identifier': '$(AppIdentifierPrefix)$(PRODUCT_BUNDLE_IDENTIFIER)',
                'com.apple.developer.team-identifier': '$(DEVELOPMENT_TEAM)',
                'keychain-access-groups': ['$(TeamIdentifierPrefix)$(PRODUCT_BUNDLE_IDENTIFIER)'],
                'platform-application': True,
            }))
            actual = signer.resolved(source, 'example.app')
            self.assertEqual(actual['application-identifier'], 'TROLLTROLL.example.app')
            self.assertEqual(actual['com.apple.developer.team-identifier'], 'TROLLTROLL')
            self.assertEqual(actual['keychain-access-groups'], ['TROLLTROLL.example.app'])
            self.assertIs(actual['platform-application'], True)
            for placeholder in ('$(UNKNOWN)', '${UNKNOWN}'):
                source.write_bytes(plistlib.dumps({'keychain-access-groups': [placeholder]}))
                with self.assertRaisesRegex(ValueError, 'Unresolved entitlement placeholder'):
                    signer.resolved(source, 'example.app')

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

    def build_fixture(self, temporary, tamper=None, removed_key='application-identifier'):
        app = Path(temporary) / 'Runner.app'
        products = [('Runner.app', 'example.app')]
        products += [('Runner.app/PlugIns/' + name + '.appex', 'example.app.' + name)
                     for name in ('ShareExtension', 'CompanionWidget')]
        products += [('Runner.app/Helpers/PhoneRunner.app', 'example.app.PhoneRunner')]
        for relative, identifier in products:
            product = Path(temporary) / relative
            product.mkdir(parents=True)
            (product / 'Info.plist').write_bytes(plistlib.dumps({
                'CFBundleIdentifier': identifier, 'CFBundleExecutable': 'executable',
            }))
            (product / 'executable').write_bytes(b'unsigned fixture')
        (app / 'dsh-runtime').mkdir()
        (app / 'dsh-runtime/runtime.zip').write_bytes(b'reviewed runtime fixture')
        output = Path(temporary) / 'output/DSH-Ha.tipa'
        inspected = []

        def run(command, **kwargs):
            if command[0] == '/usr/bin/codesign':
                if '--entitlements' in command:
                    # The mock executable contains exactly the policy supplied to codesign.
                    product = Path(command[-1])
                    ent = Path(command[command.index('--entitlements') + 1]).read_bytes()
                    (product / 'executable').write_bytes(ent)
            elif command[0] == '/usr/bin/ditto':
                payload = Path(command[-2])
                with zipfile.ZipFile(command[-1], 'w') as archive:
                    for path in payload.rglob('*'):
                        if path.is_file():
                            data = path.read_bytes()
                            if tamper and path.parent.name == tamper and path.name == 'executable':
                                actual = plistlib.loads(data)
                                actual.pop(removed_key)
                                data = plistlib.dumps(actual)
                            archive.writestr(path.relative_to(payload.parent).as_posix(), data)
            else:
                self.fail('Unexpected command: ' + str(command))

        def read_entitlements(path):
            actual = path.read_bytes()
            inspected.append(plistlib.loads(actual)['com.apple.developer.team-identifier'])
            return actual

        with patch.object(signer.subprocess, 'run', side_effect=run), \
                patch.object(signer, 'entitlement_bytes', side_effect=read_entitlements):
            signer.build(app, output)
        return output, inspected

    def test_build_verifies_all_packaged_processes_and_keeps_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            output, inspected = self.build_fixture(temporary)
            self.assertEqual(inspected, ['TROLLTROLL'] * 4)
            report = json.loads(output.with_suffix('.report.json').read_text())
            self.assertEqual(len(report['packagedProcesses']), 4)
            self.assertTrue(report['packagedEntitlementsVerified'])
            for root, process in report['packagedProcesses'].items():
                actual = process['entitlements']
                self.assertEqual(actual['application-identifier'], 'TROLLTROLL.' + process['bundleId'])
                if root == 'Payload/Runner.app/':
                    signer.validate(actual, plistlib.loads(signer.POLICY.read_bytes()))
                else:
                    self.assertNotIn('com.apple.private.security.no-sandbox', actual)
            self.assertEqual((Path(temporary) / 'Runner.app/executable').read_bytes(), b'unsigned fixture')

    def test_build_rejects_missing_identity_in_each_packaged_nested_process(self):
        for name in ('ShareExtension.appex', 'CompanionWidget.appex', 'PhoneRunner.app'):
            with self.subTest(process=name), tempfile.TemporaryDirectory() as temporary:
                with self.assertRaisesRegex(ValueError, 'application-identifier'):
                    self.build_fixture(temporary, tamper=name)
                self.assertFalse((Path(temporary) / 'output/DSH-Ha.report.json').exists())

    def test_build_rejects_missing_packaged_permissions(self):
        for name, key in [('Runner.app', 'platform-application'),
                          ('ShareExtension.appex', 'com.apple.security.application-groups'),
                          ('CompanionWidget.appex', 'keychain-access-groups'),
                          ('PhoneRunner.app', 'com.apple.security.application-groups')]:
            with self.subTest(process=name), tempfile.TemporaryDirectory() as temporary:
                with self.assertRaisesRegex(ValueError, key):
                    self.build_fixture(temporary, tamper=name, removed_key=key)


if __name__ == '__main__':
    unittest.main()
