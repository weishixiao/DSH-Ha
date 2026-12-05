#!/usr/bin/env python3
"""Validate the alpha.2 plugin list-index port on the actual alpha.2 lock prefix."""
import argparse, hashlib, importlib.util, json, os, shutil
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
MODULE_DIR = (Path(os.environ.get('RUNNER_TEMP') or HERE.parent / '.work') / 'pm-list-index-modules').resolve()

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
    spec = importlib.util.spec_from_file_location('pm_rtbuild', REPO / 'runtime/lib/rtbuild.py')
    rtbuild = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rtbuild)
    patch = HERE / 'zzzzzzz-plugin-list-index-alpha2.diff'
    parsed = rtbuild.parse_unified_diff(patch.read_text(encoding='utf-8'))
    relative = 'node_modules/@deepseek-ai/dsh-plugin-manager/lib/index.js'
    if len(parsed) != 1 or parsed[0][0] != relative:
        raise ValueError('unexpected plugin list-index candidate target')
    source = prefix / relative
    original = source.read_bytes()
    candidate = rtbuild.apply_hunks(original.decode('utf-8'), parsed[0][1], patch.name)
    if 'const inventory = await readPluginInventory(this.ctx);' not in candidate:
        raise ValueError('alpha.2 inventory split missing')
    if 'inventory.entries.length === 0) return []' not in candidate:
        raise ValueError('empty-inventory short-circuit missing')
    if 'candidatesById.get(actual?.options.id)' not in candidate:
        raise ValueError('candidate index lookup missing')
    if MODULE_DIR.exists():
        shutil.rmtree(MODULE_DIR, ignore_errors=True)
    MODULE_DIR.mkdir(parents=True, exist_ok=True)
    module = MODULE_DIR / 'manager.mjs'
    module.write_text(candidate, encoding='utf-8', newline='\n')
    syntax = subprocess.run([args.node, '--check', str(module)], capture_output=True, text=True)
    env = dict(os.environ, DSH_PREFIX=str(prefix), LIST_INDEX_MODULE=str(module))
    tests = subprocess.run([args.node, '--test', '--test-reporter=tap', str(HERE / 'plugin-manager-list-index-alpha2.test.mjs')],
                           env=env, capture_output=True, text=True, timeout=180)
    unchanged = source.read_bytes() == original
    passed = unchanged and syntax.returncode == tests.returncode == 0
    report = {'schema': 1, 'dshVersion': version, 'passed': passed, 'prefixUnchanged': unchanged,
              'patchSha256': hashlib.sha256(patch.read_bytes()).hexdigest(),
              'beforeSha256': hashlib.sha256(original).hexdigest(),
              'afterSha256': hashlib.sha256(candidate.encode()).hexdigest(),
              'preservedContract': 'empty inventory short-circuits; live Loader read after inventory await; first-wins id maps; duplicate ids and name/ownership checks unchanged',
              'syntaxExitCode': syntax.returncode,
              'tests': {'exitCode': tests.returncode, 'output': tests.stdout, 'stderr': tests.stderr}}
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'passed': passed, 'prefixUnchanged': unchanged, 'syntax': syntax.returncode, 'tests': tests.returncode}))
    return 0 if passed else 1

if __name__ == '__main__':
    raise SystemExit(main())
