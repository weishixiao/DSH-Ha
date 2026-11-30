#!/usr/bin/env python3
"""Specialize a verified alpha.2 shared payload for iOS, then audit and publish it.

This accepts an already-composed expanded tree, not an unpatched npm prefix.
It never creates patch pins or changes the OHOS composition contract.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_source(expanded, composer):
    expanded = expanded.resolve(strict=True)
    manifest = json.loads((expanded / 'manifest.json').read_bytes())
    if (manifest.get('schema'), manifest.get('dshVersion'), manifest.get('nodeVersion')) != (1, '0.2.3-alpha.2', '24.22.3'):
        raise ValueError('iOS alpha.2 requires schema 1, DSH 0.2.3-alpha.2 and Node 24.22.3')
    rows = manifest['files']
    names = [row['path'] for row in rows]
    if not rows or names != sorted(set(names)):
        raise ValueError('Source manifest requires unique sorted paths')
    for row in rows:
        composer.safe_path(row['path'])
        path = expanded / 'files' / row['path']
        if path.is_symlink() or not path.is_file():
            raise ValueError('Source manifest member is not a regular file: ' + row['path'])
        data = path.read_bytes()
        if row['size'] != len(data) or row['sha256'] != composer.digest(data):
            raise ValueError('Source manifest member hash/size differs: ' + row['path'])
    actual = {path.relative_to(expanded / 'files').as_posix() for path in composer.records(expanded / 'files')}
    if actual != set(names):
        raise ValueError('Source payload file set differs from manifest')
    package_path = 'node_modules/@deepseek-ai/dsh/package.json'
    if package_path not in names:
        raise ValueError('Source payload lacks DSH package identity')
    package = json.loads((expanded / 'files' / package_path).read_bytes())
    if package.get('version') != manifest['dshVersion']:
        raise ValueError('Source DSH package identity differs from manifest')
    node_path = 'runtime/ohos/node-version.json'
    if node_path not in names or json.loads((expanded / 'files' / node_path).read_bytes()) != '24.22.3':
        raise ValueError('Source host Node identity differs from the iOS framework')
    return manifest


def compose(expanded, out, node, esbuild_prefix, omissions):
    expanded = expanded.resolve(strict=True)
    out = out.absolute()
    if out.exists() or out.is_symlink() or out.resolve().is_relative_to(expanded) or expanded.is_relative_to(out.resolve()):
        raise ValueError('Use a new output outside the source payload')
    composer = load('ios_alpha2_shared_composer', ROOT / 'runtime/ohos/package/compose-runtime.py')
    manifest = validate_source(expanded, composer)
    specializer = load('ios_alpha2_specializer', Path(__file__).with_name('specialize-runtime.py'))
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.ios-alpha2-', dir=out.parent) as temporary:
        verified = Path(temporary) / 'verified-source'
        source_composer = composer.Composer(verified / 'files')
        for row in manifest['files']:
            source_composer.add(expanded / 'files' / row['path'], expanded / 'files',
                                'verified-shared-input', row['path'])
        verified_manifest = dict(manifest, files=sorted(source_composer.payload.values(), key=lambda row: row['path']))
        if verified_manifest['files'] != manifest['files']:
            raise ValueError('Input changed during verified source staging')
        (verified / 'manifest.json').write_bytes(composer.json_bytes(verified_manifest))
        staged = Path(temporary) / 'result'
        specializer.specialize(verified, staged, composer)
        (staged / 'input-files.json').write_bytes(composer.json_bytes(source_composer.inputs))
        audit_report = staged / 'imports-report.json'
        command = [str(node), '--experimental-import-meta-resolve',
                   str(ROOT / 'runtime/ohos/package/audit-imports.mjs'),
                   str(staged / 'expanded/dsh-runtime/files'), str(esbuild_prefix), str(omissions), str(audit_report)]
        checked = subprocess.run(command, capture_output=True, text=True, timeout=180)
        if checked.returncode:
            raise ValueError('iOS import audit failed: ' + checked.stdout + checked.stderr)
        report = json.loads((staged / 'ios-report.json').read_bytes())
        report.update({'target': 'ios', 'dshVersion': '0.2.3-alpha.2', 'nodeVersion': '24.22.3',
                       'inputManifestSha256': composer.digest((expanded / 'manifest.json').read_bytes()),
                       'importsReportSha256': composer.digest(audit_report.read_bytes()),
                       'inputKind': 'verified-shared-expanded-payload'})
        (staged / 'ios-report.json').write_bytes(composer.json_bytes(report))
        # Specializer already performs ZIP32 member/hash round trip. Audit all final
        # iOS rewrites before publication; a failed audit leaves no partial output.
        staged.rename(out)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expanded', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--node', type=Path, required=True)
    parser.add_argument('--esbuild-prefix', type=Path, required=True)
    parser.add_argument('--dynamic-omissions', type=Path, required=True,
                        help='Exact reviewed final iOS importer hashes; stale omissions fail audit')
    args = parser.parse_args()
    report = compose(args.expanded, args.out, args.node, args.esbuild_prefix, args.dynamic_omissions)
    print(json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    main()
