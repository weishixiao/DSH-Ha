#!/usr/bin/env python3
"""Validate the alpha.2 route-guard candidate against a pristine lock prefix."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--node', required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    prefix = args.prefix.resolve(strict=True)
    package = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))
    if package['version'] != '0.2.3-alpha.2':
        parser.error('route-guard candidate requires an alpha.2 lock prefix')
    spec = importlib.util.spec_from_file_location('route_rtbuild', REPO / 'runtime/lib/rtbuild.py')
    rtbuild = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rtbuild)
    patch = HERE / 'route-guard-alpha2.diff'
    parsed = rtbuild.parse_unified_diff(patch.read_text(encoding='utf-8'))
    if len(parsed) != 1:
        parser.error('route guard must change exactly one WebServer module')
    relative, hunks = parsed[0]
    if relative != 'node_modules/@deepseek-ai/dsh-host-webserver/lib/index.js':
        parser.error('unexpected route-guard target')
    source = prefix / relative
    original = source.read_bytes()
    candidate = rtbuild.apply_hunks(original.decode('utf-8'), hunks, patch.name)
    with tempfile.TemporaryDirectory(prefix='alpha2-route-') as directory:
        module = Path(directory) / 'webserver.mjs'
        module.write_text(candidate, encoding='utf-8', newline='\n')
        syntax = subprocess.run([args.node, '--check', str(module)], capture_output=True, text=True)
        env = dict(os.environ, DSH_PREFIX=str(prefix), WEBSERVER_MODULE=str(module))
        tests = subprocess.run([args.node, '--test', str(HERE / 'route-guard-alpha2.test.mjs')],
                               env=env, capture_output=True, text=True)
    unchanged = source.read_bytes() == original
    report = {'schema': 1, 'dshVersion': package['version'], 'patchSha256': hashlib.sha256(patch.read_bytes()).hexdigest(),
              'beforeSha256': hashlib.sha256(original).hexdigest(),
              'afterSha256': hashlib.sha256(candidate.encode('utf-8')).hexdigest(),
              'prefixUnchanged': unchanged,
              'syntax': {'exitCode': syntax.returncode, 'stdout': syntax.stdout, 'stderr': syntax.stderr},
              'tests': {'exitCode': tests.returncode, 'stdout': tests.stdout, 'stderr': tests.stderr}}
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'syntax': syntax.returncode, 'tests': tests.returncode, 'prefixUnchanged': unchanged}))
    return 0 if unchanged and syntax.returncode == tests.returncode == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
