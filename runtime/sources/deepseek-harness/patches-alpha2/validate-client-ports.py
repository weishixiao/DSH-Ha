#!/usr/bin/env python3
"""Run alpha.2 manifest/newline candidate regressions without editing the prefix."""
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
CASES = (
    ('client-modules-manifest-read', 'node_modules/@deepseek-ai/dsh-client-modules/lib/index.js', 'CLIENT_MODULES_MODULE', 'one metadata lookup'),
    ('web-composer-mobile-newline', 'node_modules/@deepseek-ai/dsh-client-ui-conversation/lib/client.js', 'CONVERSATION_MODULE', 'plain mobile Enter'),
)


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
    spec = importlib.util.spec_from_file_location('client_rtbuild', REPO / 'runtime/lib/rtbuild.py')
    rt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rt)
    rows = []
    for name, relative, variable, pattern in CASES:
        patch = HERE / (name + '-alpha2.diff')
        test = HERE / (name + '-alpha2.test.mjs')
        parsed = rt.parse_unified_diff(patch.read_text(encoding='utf-8'))
        if len(parsed) != 1 or parsed[0][0] != relative:
            raise ValueError('unexpected candidate target: ' + name)
        source = prefix / relative
        original = source.read_bytes()
        candidate = rt.apply_hunks(original.decode('utf-8'), parsed[0][1], patch.name)
        env = dict(os.environ, DSH_PREFIX=str(prefix))
        env[variable] = str(source)
        baseline = subprocess.run([args.node, '--test', '--test-reporter=tap', '--test-name-pattern=' + pattern, str(test)],
                                  env=env, capture_output=True, text=True)
        with tempfile.TemporaryDirectory(prefix='alpha2-client-') as directory:
            module = Path(directory) / 'candidate.mjs'
            module.write_text(candidate, encoding='utf-8', newline='\n')
            syntax = subprocess.run([args.node, '--check', str(module)], capture_output=True, text=True)
            env[variable] = str(module)
            fixed = subprocess.run([args.node, '--test', '--test-reporter=tap', str(test)], env=env, capture_output=True, text=True)
        unchanged = source.read_bytes() == original
        passed = (unchanged and baseline.returncode == 1 and syntax.returncode == fixed.returncode == 0
                  and '# fail 1' in baseline.stdout and '# fail 0' in fixed.stdout and '# skipped 0' in fixed.stdout)
        rows.append({'name': name, 'passed': passed, 'prefixUnchanged': unchanged,
                     'patchSha256': hashlib.sha256(patch.read_bytes()).hexdigest(),
                     'testSha256': hashlib.sha256(test.read_bytes()).hexdigest(),
                     'beforeSha256': hashlib.sha256(original).hexdigest(),
                     'afterSha256': hashlib.sha256(candidate.encode()).hexdigest(),
                     'baseline': {'exitCode': baseline.returncode, 'output': baseline.stdout, 'stderr': baseline.stderr},
                     'syntaxExitCode': syntax.returncode,
                     'fixed': {'exitCode': fixed.returncode, 'output': fixed.stdout, 'stderr': fixed.stderr}})
    args.report.write_text(json.dumps({'schema': 1, 'dshVersion': version, 'cases': rows}, indent=2) + '\n', encoding='utf-8')
    print(json.dumps([{'name': r['name'], 'passed': r['passed'], 'prefixUnchanged': r['prefixUnchanged']} for r in rows]))
    return 0 if all(r['passed'] for r in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main())
