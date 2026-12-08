#!/usr/bin/env python3
"""Strict read-only six-contract Web Search validation; four absolute path args.

Shipped controller and SettingsFormModel execute unchanged; store/RPC and scope
boundaries are adapted, not a browser, Host, factory-mount or persistence proof.
The prefix is read only. The owning process must keep it exclusive during run.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
ORIGINAL = 'web-search-key-write-result.diff'
REL = 'node_modules/@deepseek-ai/dsh-client-ui-settings-web-search/lib/client.js'
TEST = HERE / 'reviewed-web-search.test.mjs'
FIRST = 'a refused key replacement preserves its draft despite an already configured key and retries without retyping'
SIXTH = 'a refused key write never reads the credential back (no-readback differential)'


def load_common():
    spec = importlib.util.spec_from_file_location('reviewed_web_common', HERE / 'validate-reviewed-ui.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def baseline_accepted(common, run):
    if not common.accepted(run, 6, 2):
        return False
    output = run.get('stdout', '')
    combined = output + '\n' + run.get('stderr', '')
    if any(marker in combined for marker in ('unhandledRejection', 'uncaughtException',
                                             'asynchronous activity', 'async activity')):
        return False
    if re.findall(r'^not ok (\d+) - (.+)$', output, re.MULTILINE) != [('1', FIRST), ('6', SIXTH)]:
        return False
    for number, title, message in [(1, FIRST, 'the staged draft text is retained'),
                                    (6, SIXTH, 'a refused write must not read the credential back')]:
        block = re.search(r'^not ok ' + str(number) + ' - ' + re.escape(title)
                          + r'\r?\n(.*?)(?=^  \.\.\.)', output, re.MULTILINE | re.DOTALL)
        if block is None or message not in block[1]:
            return False
        for key, value in [('code', 'ERR_ASSERTION'), ('name', 'AssertionError'), ('operator', 'strictEqual')]:
            if re.search(r'^  ' + key + r': [\'\"]?' + value + r'[\'\"]?\s*$', block[1], re.MULTILINE) is None:
                return False
    return True


def script_for(test, page, frontend):
    script = test.read_text(encoding='utf-8')
    for anchor, source in [("readFileSync(pagePath, 'utf8')", page),
                           ("readFileSync(frontendPath, 'utf8')", frontend)]:
        if script.count(anchor) != 1:
            raise ValueError('Fixture source-read contract changed: ' + anchor)
        script = script.replace(anchor, json.dumps(source, ensure_ascii=True))
    return script


def validate(common, prefix, node, work, timeout):
    chain = common.load_chain()
    rt = chain.load_rtbuild(REPO)
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    candidate = ports[ORIGINAL]
    overlay = {}
    predecessors = chain.walk(rt, REPO, prefix, 'ohos', ports=ports,
                              strict_ports=True, stop_before=ORIGINAL, overlay_out=overlay)
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != REL or not parsed[0][1]:
        raise ValueError('Expected one nonempty Web Search target')
    baseline_page = overlay.get(REL)
    if baseline_page is None:
        baseline_page = (prefix / REL).read_text(encoding='utf-8')
    fixed_page = rt.apply_hunks(baseline_page, parsed[0][1], candidate.name)
    assets = prefix / 'node_modules/@deepseek-ai/dsh-web-frontend/dist/assets'
    entries = list(assets.glob('index-*.js'))
    if len(entries) != 1:
        raise ValueError('Exactly one shipped frontend index required')
    frontend_rel = entries[0].relative_to(prefix).as_posix()
    frontend = overlay.get(frontend_rel)
    if frontend is None:
        frontend = entries[0].read_text(encoding='utf-8')
    baseline = common.execute(node, script_for(TEST, baseline_page, frontend), prefix, work, timeout)
    fixed = common.execute(node, script_for(TEST, fixed_page, frontend), prefix, work, timeout)
    return {'candidate': str(candidate), 'candidateSha256': hashlib.sha256(candidate.read_bytes()).hexdigest(),
            'test': str(TEST), 'testSha256': hashlib.sha256(TEST.read_bytes()).hexdigest(),
            'frontendSha256': hashlib.sha256(frontend.encode()).hexdigest(),
            'beforePageSha256': hashlib.sha256(baseline_page.encode()).hexdigest(),
            'afterPageSha256': hashlib.sha256(fixed_page.encode()).hexdigest(),
            'predecessors': predecessors, 'baseline': baseline, 'fixed': fixed,
            'passed': baseline_accepted(common, baseline) and common.accepted(fixed, 6)}


def main(argv=None):
    common = load_common()
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'report', 'work-dir'):
        parser.add_argument('--' + name, type=common.absolute, required=True)
    parser.add_argument('--timeout', type=float, default=60)
    args = parser.parse_args(argv)
    prefix = args.prefix.resolve(strict=True)
    node = args.node.resolve(strict=True)
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0:
        parser.error('Positive timeout required')
    if report.is_relative_to(prefix) or work.is_relative_to(prefix):
        parser.error('Work and report must be outside prefix')
    document = {'schema': 1, 'prefix': str(prefix), 'repo': str(REPO), 'passed': False,
                'proofScope': 'Six synthetic scoped controller/model contracts; no actual Host, credentials, page factory, DOM, persistence or device proof'}
    before_hash, before = common.fingerprint(prefix)
    document['prefixBeforeSha256'] = before_hash
    try:
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires pristine alpha.2 prefix')
        document['dshVersion'] = version
        work.mkdir(parents=True, exist_ok=True)
        document['result'] = validate(common, prefix, node, work, args.timeout)
    except (Exception, SystemExit) as error:
        document['error'] = str(error)
    finally:
        after_hash, after = common.fingerprint(prefix)
        document['prefixAfterSha256'] = after_hash
        document['prefixUnchanged'] = before == after
        document['changedPaths'] = [name for name in sorted(before.keys() | after.keys()) if before.get(name) != after.get(name)]
    document['passed'] = (not document.get('error') and document['prefixUnchanged']
                          and document.get('result', {}).get('passed', False))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(document, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': document['passed'], 'prefixUnchanged': document['prefixUnchanged'], 'report': str(report)}))
    return 0 if document['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
