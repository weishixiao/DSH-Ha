#!/usr/bin/env python3
"""Build the private team-recovery experiment prefix from repo lock inputs.

Constructs a dedicated prefix per side (pristine / patched) without touching the
shared compose lock-prefix or any registry evidence:
  1. copy the repo lock's package.json/package-lock.json into a fresh prefix
  2. npm ci --ignore-scripts --omit=optional --include=dev (optional native
     packages stay out, exactly like the compose prefix)
  3. provision the optional native flock addon exactly per its own lock entry
     (resolved URL + sha512 integrity, safe tar extract)
  4. patched side only: apply the candidate diff to the target module

Fails explicitly on any non-Linux x86_64/aarch64 host.

Path safety: --work is resolved and must stay outside the repo lock dir; the
prefix itself is created under it. --report is caller-chosen (this script does
not sandbox arbitrary CLI report paths); the experiment workflow passes fixed
safe paths under $RUNNER_TEMP.
"""
import argparse, base64, hashlib, importlib.util, io, json, pathlib, platform, shutil, subprocess, sys, tarfile, urllib.request

SUPPORTED = (('Linux', 'x86_64', 'x64'), ('Linux', 'aarch64', 'arm64'))


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lock-dir', type=pathlib.Path, required=True)
    parser.add_argument('--work', type=pathlib.Path, required=True)
    parser.add_argument('--side', choices=['pristine', 'patched'], required=True)
    parser.add_argument('--patch', type=pathlib.Path, help='candidate diff (patched side only)')
    parser.add_argument('--report', type=pathlib.Path, help='write the identity report here')
    args = parser.parse_args()

    system, machine, cpu = platform.system(), platform.machine(), None
    match = next((c for s, m, c in SUPPORTED if s == system and m == machine), None)
    if match is None:
        raise SystemExit('experiment requires Linux x86_64/aarch64; got %s %s' % (system, machine))
    cpu = match

    lock_dir = args.lock_dir.resolve(strict=True)
    for name in ('package.json', 'package-lock.json'):
        if not (lock_dir / name).is_file():
            raise SystemExit('lock input missing: ' + name)
    version = json.loads((lock_dir / 'package.json').read_text(encoding='utf-8'))['dependencies']['@deepseek-ai/dsh']
    if version != '0.2.3-alpha.2':
        raise SystemExit('lock dependency version differs: ' + version)
    node_version = subprocess.check_output(['node', '--version'], text=True).strip()
    npm_version = subprocess.check_output(['npm', '--version'], text=True).strip()

    work = args.work.resolve()
    if work == lock_dir or lock_dir in work.parents:
        raise SystemExit('work dir must stay outside the repo lock dir')
    prefix = work / ('lock-prefix-e-' + args.side)
    if prefix.exists():
        shutil.rmtree(prefix)
    prefix.mkdir(parents=True)
    for name in ('package.json', 'package-lock.json'):
        shutil.copyfile(lock_dir / name, prefix / name)

    lock_packages = json.loads((lock_dir / 'package-lock.json').read_text(encoding='utf-8'))['packages']
    if lock_packages.get('node_modules/@deepseek-ai/dsh', {}).get('version') != version:
        raise SystemExit('lock node_modules dsh entry differs')

    env = dict(__import__('os').environ)
    result = subprocess.run(['npm', 'ci', '--ignore-scripts', '--omit=optional', '--include=dev',
                             '--no-audit', '--no-fund'], cwd=prefix, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit('npm ci failed:\n' + result.stdout[-2000:] + result.stderr[-2000:])
    installed = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
    if installed != version:
        raise SystemExit('installed dsh version differs: ' + installed)

    relative = 'node_modules/@deepseek-ai/node-addon-system-linux-' + cpu
    lock = json.loads((prefix / 'package-lock.json').read_text(encoding='utf-8'))
    if relative not in lock['packages']:
        raise SystemExit('lock has no entry for ' + relative)
    entry = lock['packages'][relative]
    destination = prefix / relative
    if not destination.is_dir():
        with urllib.request.urlopen(entry['resolved'], timeout=60) as response:
            payload = response.read()
        algorithm, encoded = entry['integrity'].split('-', 1)
        if algorithm != 'sha512' or base64.b64encode(hashlib.sha512(payload).digest()).decode() != encoded:
            raise SystemExit('native addon integrity differs from the lock')
        destination.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(payload), mode='r:gz') as bundle:
            for member in bundle.getmembers():
                name = pathlib.Path(member.name)
                if not name.parts or name.parts[0] != 'package' or member.issym() or member.islnk():
                    raise SystemExit('unexpected native tar member')
                target = destination.joinpath(*name.parts[1:])
                if not target.resolve().is_relative_to(destination.resolve()):
                    raise SystemExit('native tar path escapes')
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with bundle.extractfile(member) as source:
                        target.write_bytes(source.read())
                    target.chmod(member.mode)
        native = {'package': relative, 'integrity': entry['integrity'], 'provisioned': True}
    else:
        native = {'package': relative, 'provisioned': False}

    target_module = None
    if args.side == 'patched':
        if args.patch is None or not args.patch.is_file():
            raise SystemExit('patched side requires --patch')
        spec = importlib.util.spec_from_file_location('rt',
            lock_dir.parents[1] / 'lib/rtbuild.py')
        rt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rt)
        rel = 'node_modules/@deepseek-ai/dsh-subagent/lib/index.js'
        parsed = rt.parse_unified_diff(args.patch.read_text(encoding='utf-8'))
        targets = [r for r, _ in parsed]
        if targets != [rel] or not parsed[0][1]:
            raise SystemExit('candidate diff must target exactly ' + rel + ' with non-empty hunks; got ' + repr(targets))
        raw = (prefix / rel).read_text(encoding='utf-8', errors='surrogateescape')
        (prefix / rel).write_text(rt.apply_hunks(raw, [h for r, hs in parsed if r == rel for h in hs],
                                                  args.patch.name), encoding='utf-8', newline='\n')
        target_module = {'path': rel, 'sha256After': sha(prefix / rel)}

    report = {
        'schema': 1,
        'side': args.side,
        'lockVersion': version,
        'installedDshVersion': installed,
        'nodeVersion': node_version,
        'npmVersion': npm_version,
        'platform': {'system': system, 'machine': machine, 'cpu': cpu},
        'prefix': str(prefix),
        'targetModule': target_module,
        'native': native,
        'lockSha256': {'package.json': sha(prefix / 'package.json'),
                       'package-lock.json': sha(prefix / 'package-lock.json')},
    }
    if args.report is not None:
        report_path = args.report.resolve()
        args.report.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps({'side': args.side, 'prefix': str(prefix), 'native': native['provisioned'],
                      'targetModule': target_module is not None}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
