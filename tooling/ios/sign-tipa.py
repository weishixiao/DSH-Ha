#!/usr/bin/env python3
"""Create a separate ad-hoc signed TIPA for a compatible special-trust installer.
This signs declared permissions; it does not prove sandbox escape or UID 0 on a device.
"""
import argparse
import hashlib
import json
import plistlib
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / 'tooling/ios/trollstore.entitlements'
TEAM_IDENTIFIER = 'TROLLTROLL'
COMPANION_GROUP = TEAM_IDENTIFIER + '.io.github.weishixiao.dshha.companion-widget'
NESTED_SOURCES = {
    'ShareExtension': 'app/ios/ShareExtension/ShareExtension.entitlements',
    'CompanionWidget': 'app/ios/CompanionWidget/CompanionWidget.entitlements',
    'PhoneRunner': 'app/ios/PhoneRunner/PhoneRunner.entitlements',
}


def align_companion_group(product):
    path = product / 'Info.plist'
    info = plistlib.loads(path.read_bytes())
    info['DSHCompanionAccessGroup'] = COMPANION_GROUP
    path.write_bytes(plistlib.dumps(info, sort_keys=False))


def validate_companion_group(info, entitlements):
    group = info.get('DSHCompanionAccessGroup')
    if group != COMPANION_GROUP or group not in entitlements.get('keychain-access-groups', []):
        raise ValueError('Companion runtime access group differs from signed permissions')
    return group


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entitlement_bytes(path):
    result = subprocess.run(['/usr/bin/codesign', '-d', '--entitlements', ':-', str(path)],
                            capture_output=True, check=True)
    for data in (result.stdout, result.stderr):
        start = data.find(b'<?xml')
        end = data.find(b'</plist>', start)
        if start >= 0 and end >= 0:
            return data[start:end + len(b'</plist>')]
    raise ValueError('Signed entitlement plist missing: ' + str(path))


def validate(actual, required):
    for key, value in required.items():
        if key not in actual or type(actual[key]) is not type(value) or actual[key] != value:
            raise ValueError('Signed entitlement differs: ' + key)
    if 'com.apple.developer.platform-application' in actual:
        raise ValueError('Incorrect platform entitlement key remained')


def resolved(source, identifier):
    text = source.read_text(encoding='utf-8')
    text = (text.replace('$(AppIdentifierPrefix)', TEAM_IDENTIFIER + '.')
            .replace('$(TeamIdentifierPrefix)', TEAM_IDENTIFIER + '.')
            .replace('$(DEVELOPMENT_TEAM)', TEAM_IDENTIFIER)
            .replace('$(PRODUCT_BUNDLE_IDENTIFIER)', identifier))
    if '$(' in text or '${' in text:
        raise ValueError('Unresolved entitlement placeholder: ' + str(source))
    entitlements = plistlib.loads(text.encode())
    entitlements['application-identifier'] = TEAM_IDENTIFIER + '.' + identifier
    entitlements['com.apple.developer.team-identifier'] = TEAM_IDENTIFIER
    return entitlements


def verify_packaged_process(archive, root, required, destination):
    info = plistlib.loads(archive.read(root + 'Info.plist'))
    executable = root + info['CFBundleExecutable']
    destination.write_bytes(archive.read(executable))
    actual_bytes = entitlement_bytes(destination)
    actual = plistlib.loads(actual_bytes)
    validate(actual, required)
    validate(actual, {'application-identifier': TEAM_IDENTIFIER + '.' + info['CFBundleIdentifier'],
                      'com.apple.developer.team-identifier': TEAM_IDENTIFIER})
    return info, actual_bytes, {'bundleId': info['CFBundleIdentifier'],
                                'executable': executable, 'entitlements': actual}


def build(app, output):
    if output.exists():
        raise ValueError('Output already exists: ' + str(output))
    policy = plistlib.loads(POLICY.read_bytes())
    validate(policy, {'platform-application': True,
                      'com.apple.private.security.no-sandbox': True,
                      'com.apple.private.security.container-required': False})
    original_runtime = sha(app / 'dsh-runtime/runtime.zip')
    with tempfile.TemporaryDirectory(prefix='dsh-tipa-') as temporary:
        work = Path(temporary)
        payload = work / 'Payload'
        payload.mkdir()
        target = payload / app.name
        shutil.copytree(app, target, symlinks=True)
        widget = target / 'PlugIns/CompanionWidget.appex'
        align_companion_group(target)
        align_companion_group(widget)
        # Sign nested code first. Each process keeps its own entitlement policy.
        nested = [p for p in target.rglob('*') if p.suffix in ('.framework', '.appex', '.app', '.dylib')]
        process_policies = {}
        for index, item in enumerate(sorted(nested, key=lambda p: len(p.parts), reverse=True)):
            command = ['/usr/bin/codesign', '--force', '--sign', '-', '--timestamp=none']
            if item.suffix in ('.appex', '.app'):
                info = plistlib.loads((item / 'Info.plist').read_bytes())
                source = NESTED_SOURCES.get(item.stem)
                if source is None:
                    raise ValueError('Unknown embedded application: ' + item.name)
                required = resolved(ROOT / source, info['CFBundleIdentifier'])
                process_policies[item.relative_to(payload).as_posix() + '/'] = required
                ent = work / ('nested-%d.plist' % index)
                ent.write_bytes(plistlib.dumps(required))
                command += ['--entitlements', str(ent), '--generate-entitlement-der']
            subprocess.run(command + [str(item)], check=True)
        info = plistlib.loads((target / 'Info.plist').read_bytes())
        entitlements = resolved(ROOT / 'app/ios/Runner/Runner.entitlements', info['CFBundleIdentifier'])
        entitlements.update(policy)
        ent = work / 'main.plist'
        ent.write_bytes(plistlib.dumps(entitlements))
        subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', '--timestamp=none',
                        '--entitlements', str(ent), '--generate-entitlement-der', str(target)], check=True)
        subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(target)], check=True)
        output.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['/usr/bin/ditto', '-c', '-k', '--keepParent', str(payload), str(output)], check=True)
        # Inspect every packaged process, not just the pre-packaging directory.
        executable = 'Payload/' + target.name + '/' + info['CFBundleExecutable']
        runtime = 'Payload/' + target.name + '/dsh-runtime/runtime.zip'
        with zipfile.ZipFile(output) as archive:
            if archive.testzip() is not None:
                raise ValueError('TIPA archive CRC failed')
            root = 'Payload/' + target.name + '/'
            packaged_info, actual_bytes, main_process = verify_packaged_process(
                archive, root, entitlements, work / 'packaged-main')
            actual = main_process['entitlements']
            main_group = validate_companion_group(packaged_info, actual)
            processes = {root: main_process}
            for index, (relative, required) in enumerate(process_policies.items()):
                nested_root = 'Payload/' + relative
                nested_info, _, process = verify_packaged_process(
                    archive, nested_root, required, work / ('packaged-nested-%d' % index))
                processes[nested_root] = process
                if nested_root == root + 'PlugIns/CompanionWidget.appex/':
                    validate_companion_group(nested_info, process['entitlements'])
            runtime_hash = hashlib.sha256(archive.read(runtime)).hexdigest()
            if runtime_hash != original_runtime:
                raise ValueError('Signing changed the reviewed runtime')
        output.with_suffix('.entitlements.plist').write_bytes(actual_bytes)
        report = {'schema': 1, 'artifact': output.name, 'sha256': sha(output), 'bytes': output.stat().st_size,
                  'bundleId': info['CFBundleIdentifier'], 'executable': executable,
                  'runtimeSha256': runtime_hash, 'entitlements': actual,
                  'signatureVerified': True, 'packagedEntitlementsVerified': True,
                  'packagedProcesses': processes,
                  'companionAccessGroupVerified': True, 'companionAccessGroup': main_group,
                  'signing': 'ad-hoc', 'installation': 'compatible TrollStore/jailbreak trust environment required',
                  'devicePermissionEffect': 'NOT_VERIFIED', 'rootUid': 'NOT_VERIFIED'}
        output.with_suffix('.report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({k: report[k] for k in ('artifact', 'sha256', 'bytes', 'signatureVerified', 'packagedEntitlementsVerified')}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    build(args.app.resolve(strict=True), args.out.resolve())
