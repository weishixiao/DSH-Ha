#!/usr/bin/env python3
"""Build the pinned upstream source into a private, symlink-free npm-layout prefix."""
import argparse
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

RUNTIME = Path(__file__).resolve().parents[1]
SOURCE = RUNTIME / 'sources/deepseek-harness'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')


def snapshot(source, destination):
    """Archive source files in a stable order, retaining upstream licenses and lockfiles."""
    excluded = {'.git', 'node_modules', '__pycache__'}
    with destination.open('wb') as stream, gzip.GzipFile(filename='', fileobj=stream, mode='wb', mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w', format=tarfile.PAX_FORMAT) as archive:
            for path in sorted(source.rglob('*')):
                if any(part in excluded for part in path.relative_to(source).parts):
                    continue
                if path.is_symlink():
                    # Directory aliases duplicate source trees and are not build inputs.
                    if path.resolve().is_dir():
                        continue
                    data = path.resolve().read_bytes()
                elif path.is_file():
                    data = path.read_bytes()
                else:
                    continue
                info = tarfile.TarInfo(path.relative_to(source).as_posix())
                info.size = len(data)
                info.mode = 0o755 if data.startswith(b'#!') else 0o644
                archive.addfile(info, io.BytesIO(data))


def unpack(destination):
    manifest = json.loads((SOURCE / 'source.json').read_text(encoding='utf-8'))
    with tempfile.TemporaryFile() as archive:
        overall = hashlib.sha256()
        for part in manifest['parts']:
            path = SOURCE / part['file']
            data = path.read_bytes()
            if len(data) != part['size'] or hashlib.sha256(data).hexdigest() != part['sha256']:
                raise ValueError('Vendored engine part differs from source.json: ' + part['file'])
            overall.update(data)
            archive.write(data)
        if overall.hexdigest() != manifest['sha256']:
            raise ValueError('Vendored engine archive differs from source.json')
        archive.seek(0)
        with tarfile.open(fileobj=archive, mode='r:gz') as bundle:
            bundle.extractall(destination, filter='data')
    root = json.loads((destination / 'package.json').read_text(encoding='utf-8'))
    if root['version'] != manifest['version'] or root['engines']['node'] != manifest['nodeRange']:
        raise ValueError('Engine version/Node requirements differ from source.json')
    if sha(destination / 'pnpm-lock.yaml') != manifest['pnpmLockSha256']:
        raise ValueError('Engine pnpm lock differs from source.json')
    return manifest


def assess(source, prefix=None, decisions_document=None):
    """Report package migrations, or replay every patch in memory against built files."""
    spec = importlib.util.spec_from_file_location('rtbuild', RUNTIME / 'lib/rtbuild.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    packages = {}
    for group in ('packages', 'apps', 'vendor', 'native'):
        for path in (source / group).rglob('package.json'):
            if 'node_modules' not in path.parts:
                packages[json.loads(path.read_text(encoding='utf-8'))['name']] = path.parent
    decision_spec = importlib.util.spec_from_file_location('engine_patch_decisions', RUNTIME / 'lib/engine_patch_decisions.py')
    decisions_module = importlib.util.module_from_spec(decision_spec)
    decision_spec.loader.exec_module(decisions_module)
    decision_path = SOURCE / 'mobile-patch-decisions.json'
    decisions = {}
    if decisions_document is None and decision_path.exists():
        decisions_document = json.loads(decision_path.read_text(encoding='utf-8'))
    if decisions_document is not None:
        manifest = json.loads((SOURCE / 'source.json').read_text(encoding='utf-8'))
        decisions = decisions_module.validate(
            decisions_document, manifest['sha256'],
            prefix_digest=tree_digest(prefix) if prefix is not None else None)
    rows, state = [], {}
    for name in module.patch_names(str(RUNTIME / 'patches')):
        files = module.parse_unified_diff((RUNTIME / 'patches' / name).read_text(encoding='utf-8'))
        missing = sorted({ '/'.join(rel.split('/')[1:3]) for rel, _ in files
                           if rel.startswith('node_modules/@deepseek-ai/dsh-')
                           and '/'.join(rel.split('/')[1:3]) not in packages })
        row = {'patch': name, 'status': 'package-moved' if missing else 'requires-built-replay'}
        if missing:
            row['missingPackages'] = missing
        decision = decisions.get(name)
        if decision is not None:
            if decision['verified']:
                row.update(status='upstream-satisfied', reason=decision['reason'])
                rows.append(row)
                continue
            row['plannedDecision'] = 'upstream-satisfied'
        if prefix is not None:
            updates = {}
            try:
                for rel, hunks in files:
                    raw = state.get(rel)
                    if raw is None:
                        raw = (prefix / rel).read_text(encoding='utf-8')
                    updates[rel] = module.apply_hunks(raw, hunks, name + ' ' + rel)
            except (OSError, SystemExit) as error:
                row['status'] = 'needs-port'
                row['reason'] = str(error)
            else:
                state.update(updates)
                row['status'] = 'replays-unpinned'
        rows.append(row)
    return {'version': json.loads((source / 'package.json').read_text(encoding='utf-8'))['version'],
            'workspacePackages': len(packages), 'builtReplay': prefix is not None, 'patches': rows}


def tree_digest(prefix):
    rows = []
    for path in prefix.rglob('*'):
        if path.is_symlink():
            raise ValueError('Source prefix contains symlink: ' + str(path))
        if path.is_file() and path.name != 'source-build.json':
            rows.append([path.relative_to(prefix).as_posix(), sha(path)])
    # Sort by POSIX relative path string: sorted(Path) order differs between
    # Windows and Linux (case + separator ordering), which would make the same
    # tree digest platform-dependent.
    rows.sort(key=lambda row: row[0])
    return hashlib.sha256(json.dumps(rows, separators=(',', ':')).encode()).hexdigest()


def supported_node(version):
    major, minor, patch = map(int, version.split('.'))
    return ((major == 24 and (minor, patch) >= (22, 3))
            or (major == 26 and (minor, patch) >= (13, 1)) or major > 26)


def verify_prefix(prefix, version, cpu, node_version=None):
    receipt = json.loads((prefix / 'source-build.json').read_text(encoding='utf-8'))
    manifest = json.loads((SOURCE / 'source.json').read_text(encoding='utf-8'))
    if receipt['sourceSha256'] != manifest['sha256'] or receipt['version'] != version:
        raise ValueError('Source prefix is not from the pinned engine/version')
    if node_version is not None:
        if not supported_node(node_version):
            raise ValueError('Target Node must satisfy ' + manifest['nodeRange'])
        if node_version.split('.')[0] != receipt['node'].split('.')[0]:
            raise ValueError('Source native dependencies require the same Node major as the target')
    if receipt['platform'] != 'linux' or receipt['cpu'] != cpu:
        raise ValueError('Source prefix native dependencies do not match target Linux CPU')
    if receipt['treeSha256'] != tree_digest(prefix):
        raise ValueError('Source prefix changed after build; provide the unpatched original')
    return receipt


def write_import_smoke(output):
    """Generate the exact module-import script executed by the source build."""
    smoke = output / 'source-import-smoke.mjs'
    smoke.write_text("for (const name of " + json.dumps([
        '@deepseek-ai/cordis', '@deepseek-ai/dsh-fs', '@deepseek-ai/dsh-fs-local',
        '@deepseek-ai/dsh-session', '@deepseek-ai/dsh-session-query',
        '@deepseek-ai/dsh-session-persistence-jsonl', '@deepseek-ai/dsh-app-boot',
        '@deepseek-ai/dsh-cmdline', '@deepseek-ai/dsh-tools/pipeline',
        '@deepseek-ai/dsh-tool-executor-ptc', '@deepseek-ai/dsh-mcp-client'])
        + ") { await import(name); console.log('IMPORTED', name); }\n",
        encoding='utf-8', newline='\n')
    return smoke


def build(args):
    output = args.out.resolve()
    work = args.work.resolve()
    if output.exists() or work.exists():
        raise ValueError('Build requires new --work and --out directories')
    work.mkdir(parents=True)
    manifest = unpack(work)
    environment = os.environ.copy()
    environment['PATH'] = str(args.node.resolve().parent) + os.pathsep + environment.get('PATH', '')
    # The source ZIP has no upstream Git history. Embed the containing application's
    # real revision explicitly, not a fabricated upstream hash or archive digest.
    environment['DSH_CLIENT_COMMIT_HASH'] = args.metadata_commit
    def run(command):
        subprocess.run(list(map(str, command)), cwd=work, env=environment, check=True)
    facts = json.loads(subprocess.check_output([str(args.node), '-p',
        'JSON.stringify({node:process.versions.node,platform:process.platform,cpu:process.arch})'], text=True))
    if not supported_node(facts['node']):
        raise ValueError('Source build requires Node ' + manifest['nodeRange'])
    pnpm = [args.node, args.pnpm]
    # Run the upstream locked build with its reviewed lifecycle allowlist, including native addons.
    installed_pnpm = subprocess.check_output(list(map(str, [*pnpm, '--version'])), env=environment, text=True).strip()
    if installed_pnpm != manifest['pnpmVersion']:
        raise ValueError('Source build requires pnpm ' + manifest['pnpmVersion'])
    run([*pnpm, 'install', '--frozen-lockfile'])
    run([*pnpm, 'run', 'build:artifacts'])
    run([*pnpm, 'run', 'build:check'])
    if sha(work / 'pnpm-lock.yaml') != manifest['pnpmLockSha256']:
        raise ValueError('Upstream build changed its frozen lockfile')
    deployed = work / 'mobile-deploy'
    # CLI declares runtime seam providers as development peers. Its production
    # closure alone omits required imports (for example dsh-fs). Upstream's
    # explicit executable closure owns those dependencies and includes the CLI.
    run([*pnpm, '--filter', 'dsh-python-runtime-closure', 'deploy', '--prod', '--frozen-lockfile',
         '--config.pnpmfile=' + str(work / 'scripts/python-runtime-deploy.pnpmfile.mjs'),
         '--config.link-workspace-packages=true', '--config.hoist-workspace-packages=false',
         '--config.node-linker=hoisted', '--config.allow-unused-patches=true', deployed])
    # Materialize links: neither phone archives nor patch input may depend on the pnpm store.
    shutil.copytree(deployed, output, symlinks=False)
    cli = output / 'node_modules/@deepseek-ai/dsh'
    if cli.exists():
        # The explicit runtime closure contains the CLI as a direct dependency.
        installed = json.loads((cli / 'package.json').read_text(encoding='utf-8'))
        if installed['name'] != '@deepseek-ai/dsh' or installed['version'] != manifest['version']:
            raise ValueError('Deployed CLI cycle has a different identity')
    else:
        cli.mkdir(parents=True)
        for path in list(output.iterdir()):
            if path.name != 'node_modules':
                shutil.move(str(path), cli / path.name)
    if not (cli / 'lib/bin.js').is_file():
        raise ValueError('Source deploy omitted the built CLI entrypoint')
    write_json(output / 'package.json', {'private': True, 'dependencies': {'@deepseek-ai/dsh': manifest['version']}})
    smoke = write_import_smoke(output)
    run([args.node, smoke])
    (output / 'UPSTREAM-LICENSE').write_bytes((work / 'LICENSE').read_bytes())
    receipt = {'schema': 1, 'version': manifest['version'], 'sourceSha256': manifest['sha256'],
               'metadataCommit': args.metadata_commit, **facts, 'treeSha256': tree_digest(output)}
    write_json(output / 'source-build.json', receipt)
    record_build_assessment(work, output, args.node)


def pending_patch_count(report):
    return sum(row['status'] in {'needs-port', 'package-moved', 'requires-built-replay'}
               for row in report['patches'])


def record_build_assessment(work, output, node):
    """Only report upstream satisfaction after regressions execute on this finalized prefix."""
    spec = importlib.util.spec_from_file_location('engine_patch_decisions', RUNTIME / 'lib/engine_patch_decisions.py')
    decisions = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(decisions)
    document = decisions.record(output, str(node), evidence_out=work / 'mobile-patch-decisions.json')
    report = assess(work, output, decisions_document=document)
    write_json(work / 'mobile-compatibility.json', report)
    print(json.dumps({'prefix': str(output), 'compatibility': str(work / 'mobile-compatibility.json'),
                      'pendingPatches': pending_patch_count(report)}))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    command = sub.add_parser('build')
    command.add_argument('--node', type=Path, required=True)
    command.add_argument('--pnpm', type=Path, required=True, help='pnpm JavaScript entrypoint')
    command.add_argument('--metadata-commit', required=True, help='real containing repository revision for upstream client metadata')
    command.add_argument('--work', type=Path, required=True)
    command.add_argument('--out', type=Path, required=True)
    command = sub.add_parser('assess')
    command.add_argument('--prefix', type=Path)
    command.add_argument('--out', type=Path, required=True)
    command = sub.add_parser('verify-prefix')
    command.add_argument('--prefix', type=Path, required=True)
    command.add_argument('--version', required=True)
    command.add_argument('--cpu', required=True)
    command.add_argument('--node-version', required=True)
    args = parser.parse_args()
    if args.command == 'build':
        build(args)
    elif args.command == 'verify-prefix':
        verify_prefix(args.prefix, args.version, args.cpu, args.node_version)
    else:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            unpack(source)
            report = assess(source, args.prefix)
        write_json(args.out, report)
        print(json.dumps({'workspacePackages': report['workspacePackages'], 'patches': len(report['patches']),
                          'packageMoved': sum(row['status'] == 'package-moved' for row in report['patches'])}))


if __name__ == '__main__':
    main()
