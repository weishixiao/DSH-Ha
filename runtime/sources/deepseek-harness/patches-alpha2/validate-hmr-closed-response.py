#!/usr/bin/env python3
"""Record a failing pristine and passing patched HMR cancellation regression."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]


def counts(output):
    return {key: int(re.search(r'^# ' + key + r' (\d+)\s*$', output, re.MULTILINE).group(1))
            for key in ('tests', 'pass', 'fail', 'skipped', 'cancelled', 'todo')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--node', required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    prefix = args.prefix.resolve(strict=True)
    package = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))
    if package['version'] != '0.2.3-alpha.2':
        parser.error('HMR candidate requires the alpha.2 lock prefix')
    spec = importlib.util.spec_from_file_location('hmr_rtbuild', REPO / 'runtime/lib/rtbuild.py')
    rtbuild = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rtbuild)
    patch = HERE / 'client-hmr-closed-response-alpha2.diff'
    parsed = rtbuild.parse_unified_diff(patch.read_text(encoding='utf-8'))
    expected = 'node_modules/@deepseek-ai/dsh-client-hmr/lib/index.js'
    if len(parsed) != 1 or parsed[0][0] != expected:
        parser.error('unexpected HMR candidate target')
    source = prefix / expected
    original = source.read_bytes()
    candidate = rtbuild.apply_hunks(original.decode('utf-8'), parsed[0][1], patch.name)
    test = HERE / 'client-hmr-closed-response-alpha2.test.mjs'
    command = [args.node, '--test', '--test-reporter=tap', str(test)]
    env = dict(os.environ, DSH_PREFIX=str(prefix), HMR_MODULE=str(source))
    baseline = subprocess.run(command, env=env, capture_output=True, text=True)
    with tempfile.TemporaryDirectory(prefix='alpha2-hmr-') as directory:
        module = Path(directory) / 'hmr.mjs'
        module.write_text(candidate, encoding='utf-8', newline='\n')
        syntax = subprocess.run([args.node, '--check', str(module)], capture_output=True, text=True)
        env['HMR_MODULE'] = str(module)
        fixed = subprocess.run(command, env=env, capture_output=True, text=True)
    pristine_counts, fixed_counts = counts(baseline.stdout), counts(fixed.stdout)
    unchanged = source.read_bytes() == original
    report = {'schema': 1, 'dshVersion': package['version'], 'prefixUnchanged': unchanged,
              'patchSha256': hashlib.sha256(patch.read_bytes()).hexdigest(),
              'testSha256': hashlib.sha256(test.read_bytes()).hexdigest(),
              'beforeSha256': hashlib.sha256(original).hexdigest(),
              'afterSha256': hashlib.sha256(candidate.encode('utf-8')).hexdigest(),
              'syntaxExitCode': syntax.returncode,
              'baseline': {'exitCode': baseline.returncode, 'counts': pristine_counts, 'output': baseline.stdout, 'stderr': baseline.stderr},
              'fixed': {'exitCode': fixed.returncode, 'counts': fixed_counts, 'output': fixed.stdout, 'stderr': fixed.stderr}}
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    passed = (unchanged and syntax.returncode == fixed.returncode == 0 and baseline.returncode == 1
              and pristine_counts == dict(tests=7, **{'pass': 6}, fail=1, skipped=0, cancelled=0, todo=0)
              and fixed_counts == dict(tests=7, **{'pass': 7}, fail=0, skipped=0, cancelled=0, todo=0))
    print(json.dumps({'baseline': pristine_counts, 'fixed': fixed_counts, 'prefixUnchanged': unchanged, 'passed': passed}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
