#!/usr/bin/env python3
"""Verify boot parser export and ConfigEditor alpha.2 path preflight semantics."""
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
    version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
    if version != '0.2.3-alpha.2':
        parser.error('requires alpha.2 lock prefix')
    spec = importlib.util.spec_from_file_location('config_rtbuild', REPO / 'runtime/lib/rtbuild.py')
    rt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rt)
    patch = HERE / 'zzz-config-editor-path-alpha2.diff'
    expected = {'dsh-app-boot', 'dsh-config-editor'}
    originals, rows = {}, []
    with tempfile.TemporaryDirectory(prefix='alpha2-config-') as directory:
        modules = Path(directory)
        for relative, hunks in rt.parse_unified_diff(patch.read_text(encoding='utf-8')):
            path = Path(relative)
            if path.parts[:2] != ('node_modules', '@deepseek-ai') or path.parts[-2:] != ('lib', 'index.js') or path.parts[2] not in expected:
                raise ValueError('unexpected config-editor target: ' + relative)
            source = prefix / relative
            original = source.read_bytes()
            originals[source] = original
            candidate = rt.apply_hunks(original.decode('utf-8'), hunks, patch.name)
            module = modules / (path.parts[2] + '.mjs')
            module.write_text(candidate, encoding='utf-8', newline='\n')
            syntax = subprocess.run([args.node, '--check', str(module)], capture_output=True, text=True)
            rows.append({'path': relative, 'beforeSha256': hashlib.sha256(original).hexdigest(),
                         'afterSha256': hashlib.sha256(candidate.encode()).hexdigest(), 'syntaxExitCode': syntax.returncode,
                         'syntaxStderr': syntax.stderr})
        env = dict(os.environ, DSH_PREFIX=str(prefix), CONFIG_MODULES=str(modules))
        tests = subprocess.run([args.node, '--test', '--test-reporter=tap', str(HERE / 'zzz-config-editor-path-alpha2.test.mjs')],
                               env=env, capture_output=True, text=True)
    unchanged = all(path.read_bytes() == original for path, original in originals.items())
    passed = unchanged and len(rows) == 2 and tests.returncode == 0 and all(row['syntaxExitCode'] == 0 for row in rows)
    document = {'schema': 1, 'dshVersion': version, 'passed': passed, 'prefixUnchanged': unchanged,
                'patchSha256': hashlib.sha256(patch.read_bytes()).hexdigest(), 'modules': rows,
                'tests': {'exitCode': tests.returncode, 'output': tests.stdout, 'stderr': tests.stderr}}
    args.report.write_text(json.dumps(document, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'modules': len(rows), 'tests': tests.returncode, 'prefixUnchanged': unchanged, 'passed': passed}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
