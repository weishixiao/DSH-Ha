#!/usr/bin/env python3
"""Validate the alpha.2 developer-header lookup port on the actual lock tree."""
import argparse, hashlib, importlib.util, json, os, pathlib, shutil, subprocess
from pathlib import Path

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[3]
PATCH = HERE / 'zzzzzzzzz-developer-header-lookup-alpha2.diff'
TEST = HERE / 'developer-header-cost-alpha2.test.mjs'
MODULES = pathlib.Path(r'E:\default-workspace\artifacts\dev-header-alpha2-modules')
PREFIX = pathlib.Path(r'E:\default-workspace\artifacts\dev-header-alpha2-prefix')
TARGETS = [
    'node_modules/@deepseek-ai/dsh-session/lib/index.js',
    'node_modules/@deepseek-ai/dsh-session/lib/types/surface.js',
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--node', required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    prefix = args.prefix.resolve(strict=True)
    version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
    if version != '0.2.3-alpha.2':
        parser.error('requires alpha.2 prefix')
    spec = importlib.util.spec_from_file_location('rtbuild', REPO / 'runtime/lib/rtbuild.py')
    rtbuild = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rtbuild)
    parsed = rtbuild.parse_unified_diff(PATCH.read_text(encoding='utf-8'))
    relative = {rel for rel, _ in parsed}
    if relative != set(TARGETS):
        raise ValueError('unexpected developer-header candidate targets: ' + str(sorted(relative)))

    # Build patched module copies in a fixed directory (tempfile fails with WinError 5).
    if MODULES.exists():
        shutil.rmtree(MODULES)
    patched = {}
    syntax = {}
    for rel in TARGETS:
        dest = MODULES / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        original = (prefix / rel).read_bytes()
        patched[rel] = rtbuild.apply_hunks(original.decode('utf-8'), dict(parsed)[rel], PATCH.name).encode()
        dest.write_bytes(patched[rel])
        check = subprocess.run([args.node, '--check', str(dest)], capture_output=True, text=True)
        syntax[rel] = check.returncode

    # Expose the patched modules through a junction prefix, run the real regression, then restore.
    pristine = {rel: (prefix / rel).read_bytes() for rel in TARGETS}
    if PREFIX.exists():
        shutil.rmtree(PREFIX, ignore_errors=True)
    PREFIX.mkdir(parents=True)
    os.system(r'cmd /c mklink /J "%s" "%s" >nul' % (PREFIX / 'node_modules', prefix / 'node_modules'))
    for rel in TARGETS:
        (PREFIX / rel).parent.mkdir(parents=True, exist_ok=True)
        (PREFIX / rel).write_bytes(pristine[rel])
    for rel in TARGETS:
        write = PREFIX / rel
        write.write_bytes(rtbuild.apply_hunks(pristine[rel].decode('utf-8'), dict(parsed)[rel], PATCH.name).encode())
    env = dict(os.environ, DSH_PREFIX=str(PREFIX))
    tests = subprocess.run([args.node, '--test', '--test-reporter=tap', str(TEST)], env=env, capture_output=True, text=True, timeout=300)
    for rel in TARGETS:
        (prefix / rel).write_bytes(pristine[rel])
    unchanged = all((prefix / rel).read_bytes() == pristine[rel] for rel in TARGETS)
    shutil.rmtree(PREFIX, ignore_errors=True)

    passed = all(code == 0 for code in syntax.values()) and tests.returncode == 0 and unchanged
    report = {
        'schema': 1, 'dshVersion': version, 'passed': passed, 'prefixUnchanged': unchanged,
        'patchSha256': hashlib.sha256(PATCH.read_bytes()).hexdigest(),
        'modules': {rel: {'beforeSha256': hashlib.sha256(pristine[rel]).hexdigest(),
                          'afterSha256': hashlib.sha256(patched[rel]).hexdigest(),
                          'syntaxExitCode': syntax[rel]} for rel in TARGETS},
        'preservedContract': 'single-addition filter path and multi-addition name map keep identical admission, restore, and surface semantics',
        'tests': {'exitCode': tests.returncode, 'output': tests.stdout, 'stderr': tests.stderr},
    }
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps({'passed': passed, 'prefixUnchanged': unchanged, 'syntax': syntax, 'tests': tests.returncode}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
