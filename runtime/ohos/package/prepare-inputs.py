#!/usr/bin/env python3
"""Prepare private OHOS composition inputs from the existing DSH, process and bridge npm locks.

No hardlink clone or lifecycle scripts. Partial failures are kept for diagnosis.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def prefix_files(prefix):
    rows = []
    paths = [prefix / 'package.json', prefix / 'package-lock.json']
    paths.extend(sorted((prefix / 'node_modules').rglob('*')))
    for path in paths:
        relative = path.relative_to(prefix).as_posix()
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            continue
        if stat.S_ISLNK(info.st_mode):
            if '/.bin/' not in '/' + relative and relative != 'node_modules/@deepseek-ai':
                raise ValueError(f'Unexpected installed symlink: {relative}')
            continue  # development-only links are never payload inputs
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError(f'Prepared input is non-regular or shared by hardlink: {relative}')
        if path.name == '.package-lock.json':
            continue  # npm installation cache is not part of a runtime
        data = path.read_bytes()
        rows.append({'path': relative, 'size': len(data), 'sha256': digest(data)})
    return sorted(rows, key=lambda row: row['path'])


def load_contract(path=None):
    selected = Path(path) if path is not None else Path(__file__).with_name('composition.json')
    config = json.loads(selected.read_text(encoding='utf-8'))
    if config.get('schema') != 1 or config.get('target') != 'ohos':
        raise ValueError('Unsupported shared composition contract target/schema')
    for key in ('dshVersion', 'nodeVersion'):
        value = config.get(key)
        if not isinstance(value, str) or not value or '/' in value or '\\' in value or value in ('.', '..'):
            raise ValueError('Invalid contract version: ' + key)
    return selected.resolve(strict=True), config


def patch_sources(repo, patches_dir=None, patch_pins=None):
    if (patches_dir is None) != (patch_pins is None):
        raise ValueError('patches-dir and patch-pins must be supplied together')
    directory = Path(patches_dir).resolve(strict=True) if patches_dir is not None else repo / 'runtime/patches'
    pins = Path(patch_pins).resolve(strict=True) if patch_pins is not None else directory / 'pins.json'
    return directory, pins


def retirement_paths(registry=None, prefix=None):
    if (registry is None) != (prefix is None):
        raise ValueError('retirement-registry and retirement-prefix must be supplied together')
    if registry is None:
        return None, None
    return Path(registry).resolve(strict=True), Path(prefix).resolve(strict=True)


def patch_binding(repo, config, patches_dir=None, patch_pins=None, retirement_registry=None, retirement_prefix=None):
    import importlib.util
    directory, pin_path = patch_sources(repo, patches_dir, patch_pins)
    spec = importlib.util.spec_from_file_location('prepared_patch_rtbuild', repo / 'runtime/lib/rtbuild.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    pins = json.loads(pin_path.read_text(encoding='utf-8'))
    names, _ = module.select_dsh_patches(pins, str(directory), 'ohos')
    names, retirement = module.retirement_selection(names, config['dshVersion'], retirement_registry, retirement_prefix)
    inputs, identity = module.dsh_patch_inputs(pins, str(directory), names, 'ohos', config['dshVersion'], retirement)
    return {'patchesDir': str(directory), 'pinsPath': str(pin_path), 'pinsSha256': digest(pin_path.read_bytes()),
            'selected': names, 'inputSha256': identity, 'inputs': inputs}


def verify_patch_report(path, binding):
    report = json.loads(Path(path).read_text(encoding='utf-8'))
    if (report.get('selected') != binding['selected'] or report.get('inputSha256') != binding['inputSha256']
            or report.get('inputs') != binding['inputs'] or report.get('target') != 'ohos'
            or report.get('dshVersion') != binding['inputs']['dshVersion']):
        raise ValueError('Prepared target report differs from selected patch sources/pins')


def verify_inputs(receipt_path, config, dsh, process, contract_path=None, patch_selection=None):
    receipt = json.loads(receipt_path.read_text())
    if contract_path is not None and receipt.get('compositionSha256') != digest(Path(contract_path).read_bytes()):
        raise ValueError('Prepared input contract differs from the selected contract')
    if patch_selection is not None and receipt.get('patchSelection') != patch_selection:
        raise ValueError('Prepared receipt differs from selected patch sources/pins')
    if receipt.get('schema') != 1 or receipt.get('installation') != config['installation']:
        raise ValueError('Input installation recipe differs from composition.json')
    if receipt.get('nodeVersion') != config['nodeVersion']:
        raise ValueError('Input preparation used a different Node version')
    for name, prefix in [('dsh', dsh), ('process', process), ('bridge', receipt_path.parent / 'bridge')]:
        actual = prefix_files(prefix)
        if receipt['files'][name] != actual:
            raise ValueError(f'Prepared {name} input bytes/file set changed after its recipe ran')
    return digest(encoded(receipt))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', choices=['ohos'], required=True)
    parser.add_argument('--node', type=Path, required=True)
    parser.add_argument('--npm', type=Path, required=True)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--contract', type=Path, help='Independent shared contract; default remains composition.json')
    for name in ('patches-dir', 'patch-pins', 'retirement-registry', 'retirement-prefix'):
        parser.add_argument('--' + name, type=Path)
    args = parser.parse_args()
    prepare(args)


def prepare(args):
    repo = Path(__file__).resolve().parents[3]
    contract_path, config = load_contract(getattr(args, 'contract', None))
    contract_pins = config.get('patchPins')
    contract_registry = config.get('retirementRegistry')
    if getattr(args, 'patch_pins', None) is not None and contract_pins is not None:
        if Path(args.patch_pins).resolve() != Path(contract_pins).resolve():
            raise ValueError('Explicit patch pins differ from the formal contract')
    if getattr(args, 'retirement_registry', None) is not None and contract_registry is not None:
        if Path(args.retirement_registry).resolve() != Path(contract_registry).resolve():
            raise ValueError('Explicit retirement registry differs from the formal contract')
    directory = Path(args.patches_dir).resolve(strict=True) if getattr(args, 'patches_dir', None) is not None else repo / 'runtime/patches'
    pin_path = Path(args.patch_pins).resolve(strict=True) if getattr(args, 'patch_pins', None) is not None else (
        Path(contract_pins).resolve() if contract_pins is not None else directory / 'pins.json')
    contract_registry_path = Path(contract_registry).resolve() if contract_registry is not None else None
    retirement_registry, retirement_prefix = retirement_paths(
        getattr(args, 'retirement_registry', None) or contract_registry_path, getattr(args, 'retirement_prefix', None))
    explicit = any(getattr(args, key, None) is not None for key in ('patches_dir', 'patch_pins', 'retirement_registry', 'retirement_prefix')) or contract_pins is not None or contract_registry is not None
    try:
        binding = patch_binding(repo, config, str(directory), str(pin_path), retirement_registry, retirement_prefix) if explicit else None
    except Exception as error:
        output = args.out.absolute()
        try:
            output.mkdir(parents=True, exist_ok=True)
            (output / 'binding-error.json').write_text(__import__('traceback').format_exc())
        except OSError:
            pass
        raise
    output = args.out.absolute()
    if output.exists() or output.is_relative_to(repo):
        raise ValueError('Use a new input directory outside the repository')
    output.mkdir(parents=True)
    environment = os.environ.copy()
    environment['PATH'] = str(args.node.resolve().parent) + os.pathsep + environment.get('PATH', '')
    commands = []

    def run(name, command, directory):
        result = subprocess.run(command, cwd=directory, env=environment, capture_output=True, text=True)
        (output / (name + '.stdout')).write_text(result.stdout)
        (output / (name + '.stderr')).write_text(result.stderr)
        commands.append({'argv': list(map(str, command)), 'cwd': str(directory), 'exitCode': result.returncode})
        (output / 'commands.json').write_bytes(encoded(commands))
        if result.returncode:
            raise ValueError(f'{name} failed; original stdout/stderr preserved')
        return result.stdout.strip()

    if run('node-version', [str(args.node), '--version'], output) != 'v' + config['nodeVersion']:
        raise ValueError('Node version differs from the fixed composition recipe')
    if run('npm-version', [str(args.npm), '--version'], output) != config['installation']['npmVersion']:
        raise ValueError('npm version differs from the fixed composition recipe')
    for name, source in [('dsh', repo / 'runtime/locks' / ('dsh-' + config['dshVersion'])),
                         ('process', repo / 'runtime/ohos/process'),
                         ('bridge', repo / 'runtime/bridge/dsh-go-bridge')]:
        prefix = output / name
        prefix.mkdir()
        for filename in ('package.json', 'package-lock.json'):
            shutil.copyfile(source / filename, prefix / filename)
        command = [str(args.npm), *config['installation']['arguments'], '--cache', str(args.cache)]
        if args.offline:
            command.append('--offline')
        run(name + '-npm-ci', command, prefix)
    patch_command = [sys.executable, '-I', '-B', str(repo / 'runtime/lib/rtbuild.py'), 'patch-dsh',
        '--prefix', str(output / 'dsh'), '--dsh-version', config['dshVersion'], '--target', 'ohos',
        '--out', str(output / 'patch-results.json'), '--target-report', str(output / 'target-report.json')]
    if explicit:
        patch_command.extend(['--patches', str(directory), '--pins', str(pin_path)])
        for option, value in (('retirement_registry', retirement_registry), ('retirement_prefix', retirement_prefix)):
            if value is not None: patch_command.extend(['--' + option.replace('_', '-'), str(value)])
    run('ohos-patches', patch_command, repo)
    if explicit:
        after = patch_binding(repo, config, str(directory), str(pin_path), retirement_registry, retirement_prefix)
        if after != binding: raise ValueError('Patch inputs changed during preparation')
        verify_patch_report(output / 'target-report.json', binding)
    helper = output / 'dsh/node_modules/@dsh-go/ohos-native'
    helper.mkdir(parents=True)
    for filename in ('index.cjs', 'package.json'):
        shutil.copyfile(repo / 'runtime/ohos/native/hap-loader' / filename, helper / filename)
    shutil.copyfile(repo / 'LICENSE', helper / 'LICENSE')
    receipt = {'schema': 1, 'nodeVersion': config['nodeVersion'], 'installation': config['installation'],
               'files': {name: prefix_files(output / name) for name in ('dsh', 'process', 'bridge')}}
    if binding is not None: receipt['patchSelection'] = binding
    if getattr(args, 'contract', None) is not None:
        receipt['compositionSha256'] = digest(contract_path.read_bytes())
    (output / 'prepared-inputs.json').write_bytes(encoded(receipt))
    print(json.dumps({'status': 'PREPARED', 'receiptSha256': digest(encoded(receipt)),
                      'dshFiles': len(receipt['files']['dsh']), 'processFiles': len(receipt['files']['process']),
                      'bridgeFiles': len(receipt['files']['bridge'])}))


if __name__ == '__main__':
    main()
