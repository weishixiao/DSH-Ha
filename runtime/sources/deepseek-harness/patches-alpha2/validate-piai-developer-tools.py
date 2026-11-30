#!/usr/bin/env python3
"""Validate the alpha.2 pi-ai developer-tool memoized lookup with the actual adapter."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
WORK = Path(os.environ.get('RUNNER_TEMP') or '.') / 'piai-devtools-alpha2-work'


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
    spec = importlib.util.spec_from_file_location('mcp_port_rtbuild', REPO / 'runtime/lib/rtbuild.py')
    rtbuild = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rtbuild)
    patch = HERE / 'zzzzzzz-piai-developer-tools-alpha2.diff'
    parsed = rtbuild.parse_unified_diff(patch.read_text(encoding='utf-8'))
    relative = 'node_modules/@deepseek-ai/dsh-llm-pi-ai/lib/index.js'
    if len(parsed) != 1 or parsed[0][0] != relative:
        raise ValueError('unexpected pi-ai developer candidate target')
    source = prefix / relative
    original = source.read_bytes()
    candidate = rtbuild.apply_hunks(original.decode('utf-8'), parsed[0][1], patch.name)
    # Preserve the alpha.2 undeclared-tool error contract.
    error_guard = 'if (tool === void 0) throw new LlmError(`pi-ai tool update references undeclared tool "${block.toolName}"`, "INVALID_REQUEST");'
    if error_guard not in candidate:
        raise ValueError('alpha.2 undeclared-tool error contract changed')
    if 'let toolsByName;' not in candidate or 'let toolCursor = 0;' not in candidate:
        raise ValueError('memoized lookup state missing')
    if candidate.count('options.tools?.find((tool) => tool.name === block.toolName)') != 1:
        raise ValueError('first lookup must remain the single find scan')
    if WORK.exists():
        import shutil
        shutil.rmtree(WORK, ignore_errors=True)
    module_dir = WORK / 'modules'
    module_dir.mkdir(parents=True)
    module = module_dir / 'dsh-llm-pi-ai.mjs'
    module.write_text(candidate, encoding='utf-8', newline='\n')
    syntax = subprocess.run([args.node, '--check', str(module)], capture_output=True, text=True)
    env = dict(os.environ, DSH_PREFIX=str(prefix), PI_MODULE=str(module))
    tests = subprocess.run([args.node, '--test', '--test-reporter=tap', str(HERE / 'piai-developer-tools-alpha2.test.mjs')],
                           env=env, capture_output=True, text=True)
    unchanged = source.read_bytes() == original
    passed = unchanged and syntax.returncode == tests.returncode == 0
    report = {'schema': 1, 'dshVersion': version, 'passed': passed, 'prefixUnchanged': unchanged,
              'patchSha256': hashlib.sha256(patch.read_bytes()).hexdigest(),
              'beforeSha256': hashlib.sha256(original).hexdigest(),
              'afterSha256': hashlib.sha256(candidate.encode()).hexdigest(),
              'preservedContract': 'alpha.2 undeclared-tool LlmError INVALID_REQUEST; first block keeps one find scan, later blocks use the memoized cursor index',
              'syntaxExitCode': syntax.returncode, 'syntaxStderr': syntax.stderr[:2000],
              'tests': {'exitCode': tests.returncode, 'output': tests.stdout, 'stderr': tests.stderr}}
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'passed': passed, 'prefixUnchanged': unchanged, 'tests': tests.returncode}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
