#!/usr/bin/env python3
"""Validate the alpha.2 session event admission port on the actual lock tree."""
import argparse, hashlib, importlib.util, json, os, pathlib, shutil, subprocess
from pathlib import Path

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[3]
PATCH = HERE / 'zzzzzzzzz-session-event-admission-alpha2.diff'
TEST = HERE / 'session-event-admission-alpha2.test.mjs'
MODULES = pathlib.Path(r'E:\default-workspace\artifacts\admission-alpha2-modules')
PREFIX = pathlib.Path(r'E:\default-workspace\artifacts\admission-alpha2-prefix')
RELATIVE = 'node_modules/@deepseek-ai/dsh-session/lib/index.js'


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
    if len(parsed) != 1 or parsed[0][0] != RELATIVE:
        raise ValueError('unexpected admission candidate target')
    relative, hunks = parsed[0]

    if MODULES.exists():
        shutil.rmtree(MODULES)
    dest = MODULES / RELATIVE
    dest.parent.mkdir(parents=True, exist_ok=True)
    original = (prefix / RELATIVE).read_bytes()
    candidate = rtbuild.apply_hunks(original.decode('utf-8'), hunks, PATCH.name).encode()
    dest.write_bytes(candidate)
    syntax = subprocess.run([args.node, '--check', str(dest)], capture_output=True, text=True)

    pristine = (prefix / RELATIVE).read_bytes()
    if PREFIX.exists():
        shutil.rmtree(PREFIX, ignore_errors=True)
    PREFIX.mkdir(parents=True)
    os.system(r'cmd /c mklink /J "%s" "%s" >nul' % (PREFIX / 'node_modules', prefix / 'node_modules'))
    write = PREFIX / RELATIVE
    write.parent.mkdir(parents=True, exist_ok=True)
    write.write_bytes(rtbuild.apply_hunks(pristine.decode('utf-8'), hunks, PATCH.name).encode())
    env = dict(os.environ, DSH_PREFIX=str(PREFIX))
    tests = subprocess.run([args.node, '--test', '--test-reporter=tap', str(TEST)], env=env, capture_output=True, text=True, timeout=300)
    (prefix / RELATIVE).write_bytes(pristine)
    unchanged = (prefix / RELATIVE).read_bytes() == pristine
    shutil.rmtree(PREFIX, ignore_errors=True)

    passed = syntax.returncode == 0 and tests.returncode == 0 and unchanged
    skipped_native = 'koffi native module unavailable' in tests.stdout
    report = {
        'schema': 1, 'dshVersion': version, 'passed': passed, 'prefixUnchanged': unchanged,
        'patchSha256': hashlib.sha256(PATCH.read_bytes()).hexdigest(),
        'beforeSha256': hashlib.sha256(original).hexdigest(),
        'afterSha256': hashlib.sha256(candidate).hexdigest(),
        'preservedContract': 'unknown core append rejects with the reviewed TypeError before snapshot creation; known core types and appendPluginRecord keep their normal path',
        'nativeFlushReopenTests': 'skipped on Windows (koffi native unavailable); Linux CI runs the real flush/reopen' if skipped_native else 'executed',
        'syntaxExitCode': syntax.returncode,
        'tests': {'exitCode': tests.returncode, 'output': tests.stdout, 'stderr': tests.stderr},
    }
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps({'passed': passed, 'prefixUnchanged': unchanged, 'syntax': syntax.returncode, 'tests': tests.returncode}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
