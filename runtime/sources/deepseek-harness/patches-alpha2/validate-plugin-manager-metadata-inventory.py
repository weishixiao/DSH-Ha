#!/usr/bin/env python3
"""Validate the alpha.2 plugin-manager metadata-inventory port on the actual alpha.2 lock prefix."""
import argparse, hashlib, importlib.util, json, os, shutil
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
MODULE_DIR = (Path(os.environ.get('RUNNER_TEMP') or HERE.parent / '.work') / 'pm-metadata-inventory-modules').resolve()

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
    spec = importlib.util.spec_from_file_location('pm_meta_rtbuild', REPO / 'runtime/lib/rtbuild.py')
    rtbuild = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rtbuild)
    patch = HERE / 'zzzzzzz-plugin-manager-metadata-inventory-alpha2.diff'
    parsed = rtbuild.parse_unified_diff(patch.read_text(encoding='utf-8'))
    relative = 'node_modules/@deepseek-ai/dsh-plugin-manager/lib/index.js'
    if len(parsed) != 1 or parsed[0][0] != relative:
        raise ValueError('unexpected metadata inventory candidate target')
    source = prefix / relative
    original = source.read_bytes()
    candidate = rtbuild.apply_hunks(original.decode('utf-8'), parsed[0][1], patch.name)
    if 'const metadata = new Map();' not in candidate or 'const readMeta = (name, base) =>' not in candidate:
        raise ValueError('per-inventory metadata cache missing')
    if 'declaredRows(name, info, readMeta)' not in candidate:
        raise ValueError('readMeta threading missing at call site')
    if 'readMeta === void 0 ? packages?.metaOf(row.name, base) : readMeta(row.name, base)' not in candidate:
        raise ValueError('declaredRows meta read missing')
    if MODULE_DIR.exists():
        shutil.rmtree(MODULE_DIR, ignore_errors=True)
    MODULE_DIR.mkdir(parents=True, exist_ok=True)
    module = MODULE_DIR / 'manager.mjs'
    module.write_text(candidate, encoding='utf-8', newline='\n')
    syntax = subprocess.run([args.node, '--check', str(module)], capture_output=True, text=True)
    env = dict(os.environ, DSH_PREFIX=str(prefix), METADATA_MODULE=str(module))
    tests = subprocess.run([args.node, '--test', '--test-reporter=tap', str(HERE / 'plugin-manager-metadata-inventory-alpha2.test.mjs')],
                           env=env, capture_output=True, text=True, timeout=180)
    unchanged = source.read_bytes() == original
    passed = unchanged and syntax.returncode == tests.returncode == 0
    report = {'schema': 1, 'dshVersion': version, 'passed': passed, 'prefixUnchanged': unchanged,
              'patchSha256': hashlib.sha256(patch.read_bytes()).hexdigest(),
              'beforeSha256': hashlib.sha256(original).hexdigest(),
              'afterSha256': hashlib.sha256(candidate.encode()).hexdigest(),
              'preservedContract': 'one synchronous inventory reuses only successful display metadata; failed and undefined reads retry; direct declaredRows without readMeta keeps uncached reads',
              'syntaxExitCode': syntax.returncode,
              'tests': {'exitCode': tests.returncode, 'output': tests.stdout, 'stderr': tests.stderr}}
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'passed': passed, 'prefixUnchanged': unchanged, 'syntax': syntax.returncode, 'tests': tests.returncode}))
    return 0 if passed else 1

if __name__ == '__main__':
    raise SystemExit(main())
