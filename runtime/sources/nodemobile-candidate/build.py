#!/usr/bin/env python3
"""Prepare a hash-pinned NodeMobile candidate; build only a reviewed source tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import posixpath
import shutil
import subprocess
import tarfile
import urllib.request

HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(spec, destination):
    if not destination.exists():
        urllib.request.urlretrieve(spec['url'], destination)
    if digest(destination) != spec['sha256']:
        raise ValueError('Source checksum mismatch: ' + str(destination))


def run(argv, cwd, capture=False):
    result = subprocess.run(list(map(str, argv)), cwd=cwd, check=True,
                            stdout=subprocess.PIPE if capture else None, text=True)
    return result.stdout.strip() if capture else None


def source_archive_filter(member, destination):
    """Keep symlink spelling deterministic across Python data-filter versions."""
    filtered = tarfile.data_filter(member, destination)
    if filtered is not None and filtered.issym():
        filtered = filtered.replace(linkname=posixpath.normpath(filtered.linkname))
        # Recheck containment after normalization; hardlink handling stays upstream-owned.
        filtered = tarfile.data_filter(filtered, destination)
    return filtered


def extract(archive, destination):
    with tarfile.open(archive) as bundle:
        bundle.extractall(destination, filter=source_archive_filter)
    roots = list(destination.iterdir())
    if len(roots) != 1 or not roots[0].is_dir():
        raise ValueError('Expected a single source root')
    return roots[0]


def validate_source(source):
    """The recipe targets Git source, not Node's pruned dist release tarball."""
    for name in ('.gitignore', '.github/workflows/linters.yml', 'src/node_version.h',
                 'deps/uv/uv.gyp', 'deps/v8/include/v8.h', 'LICENSE'):
        if not (source / name).is_file():
            raise ValueError('Incomplete upstream Git source: missing ' + name)


def git_source_configuration(source, git):
    """Record only tree-relevant Git settings, never remote or credential config."""
    values = {}
    for key in ('core.autocrlf', 'core.filemode', 'core.ignorecase', 'core.precomposeunicode',
                'core.symlinks', 'core.eol'):
        result = subprocess.run([str(git), 'config', '--get', key], cwd=source,
                                capture_output=True, text=True)
        if result.returncode not in (0, 1):
            result.check_returncode()
        values[key] = result.stdout.strip() if result.returncode == 0 else None
    return values


def write_tree_manifest(source, destination, git):
    """Export only indexed paths, modes and object IDs, including unusual path names."""
    data = subprocess.check_output([str(git), 'ls-files', '--stage', '-z'], cwd=source)
    entries = []
    for record in data.split(b'\0'):
        if not record:
            continue
        metadata, path = record.split(b'\t', 1)
        mode, oid, stage = metadata.decode('ascii').split(' ')
        if stage != '0':
            raise ValueError('Unmerged source index entry')
        entries.append({'path': path.decode('utf-8'), 'mode': mode, 'oid': oid})
    destination.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + '\n',
                           encoding='utf-8', newline='\n')
    return entries


def verify_tree(source, pin, git):
    actual = run([git, 'write-tree'], source, capture=True)
    expected = pin.get('expectedTree')
    if not expected or actual != expected:
        raise ValueError('Candidate tree is not reviewed: observed=' + actual + ', expected=' + str(expected))
    return actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare', 'build'])
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--git', default='git')
    args = parser.parse_args()
    pin = json.loads((HERE / 'source.json').read_text(encoding='utf-8'))
    work = args.work.resolve()
    if args.command == 'prepare':
        if work.exists():
            raise ValueError('Use a new --work directory')
        if os.name == 'nt':
            raise ValueError('Prepare on Linux/macOS to preserve POSIX modes and symlinks')
        work.mkdir(parents=True)
        for name in ('recipe', 'node'):
            download(pin[name], work / (name + '.tar.gz'))
        recipe = extract(work / 'recipe.tar.gz', work / 'recipe')
        source = extract(work / 'node.tar.gz', work / 'node')
        validate_source(source)
        run([args.git, 'init', '--quiet'], source)
        run([args.git, 'config', 'core.autocrlf', 'false'], source)
        run([args.git, 'config', 'core.filemode', 'true'], source)
        # No commits: the index is used only to reproduce Git's source-tree digest.
        run([args.git, 'add', '-f', '--', '.'], source)
        patches = [line.strip() for line in (recipe / 'patches/series').read_text().splitlines()
                   if line.strip() and not line.startswith('#')]
        patch_results = []
        for name in patches:
            patch = recipe / 'patches' / name
            stat = run([args.git, 'apply', '--stat', patch], source, capture=True)
            if not stat:
                raise ValueError('Patch has no applicable file changes: ' + name)
            print('APPLY', name, stat, flush=True)
            run([args.git, 'apply', '--check', '--index', '--whitespace=nowarn', patch], source)
            run([args.git, 'apply', '--index', '--whitespace=nowarn', patch], source)
            patch_results.append({'patch': name, 'stat': stat})
        shutil.copytree(recipe / 'mobile-src', source, dirs_exist_ok=True, symlinks=True)
        header = source / 'src/node_mobile_version.h'
        text = header.read_text(encoding='utf-8')
        old = '#define NODE_MOBILE_PATCH_VERSION 1'
        if text.count(old) != 1:
            raise ValueError('Recipe mobile version header changed')
        header.write_text(text.replace(old, '#define NODE_MOBILE_PATCH_VERSION 3'), encoding='utf-8', newline='\n')
        run([args.git, 'add', '-f', '--', '.'], source)
        observed = run([args.git, 'write-tree'], source, capture=True)
        write_tree_manifest(source, work / 'source-tree-manifest.json', args.git)
        receipt = {'recipeCommit': pin['recipeCommit'], 'nodeVersion': pin['nodeVersion'],
                   'source': str(source), 'observedTree': observed, 'patches': patches,
                   'patchResults': patch_results,
                   'gitConfiguration': git_source_configuration(source, args.git),
                   'status': 'review-required' if not pin.get('expectedTree') else 'prepared'}
        (work / 'prepared.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8', newline='\n')
        verify_tree(source, pin, args.git)
    else:
        if platform.system() != 'Darwin' or platform.machine() != 'arm64':
            raise ValueError('Framework build requires Apple Silicon macOS with Xcode')
        receipt = json.loads((work / 'prepared.json').read_text())
        source = Path(receipt['source'])
        # Re-index to detect source mutations since preparation, before compiling.
        run([args.git, 'add', '-f', '--', '.'], source)
        verify_tree(source, pin, args.git)
        environment = os.environ.copy()
        environment['NODEJS_MOBILE_FLAVOR'] = 'full'
        # The recipe's no-argument path builds both slices and then looks for them
        # under out_ios: build_framework_for_arm64_device writes into
        # out_ios_arm64 because set_framework_target_dir("arm64") pointed
        # FRAMEWORK_TARGET_DIR there, but combine_frameworks re-points the same
        # variable to out_ios, so xcodebuild -create-xcframework is handed a path
        # that does not exist ("the path does not point to a valid framework").
        # Drive the documented per-slice entry points and assemble the
        # xcframework from the directories the slices actually produce.
        for slice_name in ('arm64', 'arm64-simulator'):
            subprocess.run(['bash', './tools/ios_framework_prepare.sh', slice_name],
                           cwd=source, env=environment, check=True)
        device = source / 'out_ios_arm64/iphoneos-arm64/Release-iphoneos/NodeMobile.framework'
        simulator = (source / 'out_ios_arm64-simulator/iphonesimulator-arm64'
                     '/Release-iphonesimulator/NodeMobile.framework')
        for framework in (device, simulator):
            if not framework.is_dir():
                raise ValueError('Slice build did not produce ' + str(framework.relative_to(source)))
        subprocess.run(['bash', './tools/copy_libnode_headers.sh', 'ios'],
                       cwd=source, env=environment, check=True)
        headers = source / 'out_ios/libnode/include'
        if not (headers / 'node/node.h').is_file():
            raise ValueError('Header export produced no node/node.h')
        shutil.copytree(headers, source / 'out_ios/include', dirs_exist_ok=True)
        output = source / 'out_ios/NodeMobile.xcframework'
        subprocess.run(['xcodebuild', '-create-xcframework',
                        '-framework', str(device), '-framework', str(simulator),
                        '-output', str(output)], cwd=source, env=environment, check=True)
        if not output.is_dir():
            raise ValueError('Build did not produce NodeMobile.xcframework')
        print(output)


if __name__ == '__main__':
    main()
