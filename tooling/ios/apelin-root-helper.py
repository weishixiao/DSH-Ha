#!/usr/bin/env python3
"""Build the optional helper through Apelin; the daemon template needs configuration."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

for key in ('APELIN_PACKAGE_DIR', 'APELIN_PROJECT_ROOT', 'APELIN_BOOTSTRAP',
            'APELIN_ARCHITECTURE', 'APELIN_BUILD_ID', 'TMPDIR'):
    if not os.environ.get(key):
        raise SystemExit(f'{key} missing; run through apelin_project_build')
if 'APELIN_PREFIX' not in os.environ:
    raise SystemExit('APELIN_PREFIX missing')
bootstrap = os.environ['APELIN_BOOTSTRAP']
if bootstrap not in ('roothide', 'rootless'):
    raise SystemExit('unsupported bootstrap')
prefix = os.environ['APELIN_PREFIX'].lstrip('/')
architecture = os.environ['APELIN_ARCHITECTURE']
version = re.search(r'^version:\s*([^+\s]+)', Path('app/pubspec.yaml').read_text(), re.M).group(1) + '-1'
with tempfile.TemporaryDirectory(prefix='dsh-helper-', dir=os.environ['TMPDIR']) as temporary:
    stage = Path(temporary)
    payload = stage / 'payload'
    binary = payload / prefix / 'usr/libexec/dsh-ha-root-helper'
    binary.parent.mkdir(parents=True)
    arches = ['arm64e'] if bootstrap == 'roothide' else ['arm64', 'arm64e']
    slices = []
    for arch in arches:
        output = stage / ('helper-' + arch)
        subprocess.run(['clang', '-arch', arch, '-fobjc-arc',
                        'runtime/ios/root-helper/main.m', '-framework', 'Foundation',
                        '-o', str(output)], check=True)
        slices.append(str(output))
    subprocess.run(['lipo', '-create', *slices, '-output', str(binary)], check=True)
    # launchd refuses to spawn a daemon without a container; RootHide needs platform-application too.
    subprocess.run(['ldid', '-S' + str(Path('runtime/ios/root-helper/dsh-ha-root-helper.entitlements')), str(binary)], check=True)
    binary.chmod(0o755)
    # Ship the launchd plist as a template outside LaunchDaemons: an upgrade must not
    # overwrite the operator's configured service (real paths, socket location, pairing).
    template = payload / prefix / 'usr/share/dsh-ha-root-helper/com.weishixiao.dsh-ha.root-helper.plist.template'
    template.parent.mkdir(parents=True)
    template.write_bytes(Path('runtime/ios/root-helper/com.weishixiao.dsh-ha.root-helper.plist').read_bytes())
    template.chmod(0o644)
    control = payload / 'DEBIAN/control'
    control.parent.mkdir()
    control.write_text(f'Package: dsh-ha-root-helper\nVersion: {version}\nArchitecture: {architecture}\n'
                       'Name: DSH-Ha Root Helper\nMaintainer: weishixiao\nAuthor: weishixiao\n'
                       'Section: Utilities\nDescription: Optional DSH-Ha root helper; daemon configuration and pairing required\n')
    output = Path(os.environ['APELIN_PACKAGE_DIR']) / f'dsh-ha-root-helper_{version}_{architecture}.deb'
    subprocess.run(['dpkg-deb', '--build', '--root-owner-group', str(payload), str(output)], check=True)
