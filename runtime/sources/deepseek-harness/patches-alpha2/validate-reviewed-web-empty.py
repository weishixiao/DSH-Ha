#!/usr/bin/env python3
"""Full 23-case no-reply projection/view contract; no actual browser or network.

Loads the complete shipped browser factory in memory, exposes real projections,
then executes original semantic assertions with React/slot boundary adapters.
The prefix is read-only. Candidate and all chain inputs are bound before/after.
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
ORIGINAL = 'web-empty-reply-notice.diff'
CANDIDATE = HERE / 'reviewed-web-empty-reply-notice-alpha2.diff'
TEST = HERE / 'reviewed-web-empty.test.mjs'
REL = 'node_modules/@deepseek-ai/dsh-client-ui-chat/lib/client.js'
MARKER = 'DSH_WEB_EMPTY_FACTORY_V1 '
BASELINE_FAILURES = [1, 2, 3, 4, 5, 6, 7, 8, 14, 19, 20, 21, 23]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def factory_evidence(run, source):
    lines = [line for line in run.get('stdout', '').splitlines() if line.startswith(MARKER)]
    if len(lines) != 1:
        return {'passed': False, 'error': 'Expected one factory marker'}
    try:
        evidence = json.loads(lines[0][len(MARKER):])
        if (evidence.get('schema') != 1 or evidence.get('bundleReads') != 1
                or evidence.get('bundleSha256') != hashlib.sha256(source.encode()).hexdigest()
                or evidence.get('factoryLoads') != ['@deepseek-ai/dsh-client-ui-chat'] * 23):
            raise ValueError('Factory read/hash/invocation evidence differs')
        return {'passed': True, **evidence}
    except (ValueError, TypeError) as error:
        return {'passed': False, 'error': str(error)}


def baseline_accepted(common, run):
    if not common.accepted(run, 23, 13):
        return False
    output = run.get('stdout', '')
    if [int(n) for n in re.findall(r'^not ok (\d+) - ', output, re.MULTILINE)] != BASELINE_FAILURES:
        return False
    if any(value in output + run.get('stderr', '') for value in ('unhandledRejection', 'uncaughtException', 'MODULE_NOT_FOUND')):
        return False
    for number in BASELINE_FAILURES:
        block = re.search(r'^not ok ' + str(number) + r' - ([^\n]+)\n(.*?)(?=^  \.\.\.)', output, re.MULTILINE | re.DOTALL)
        if block is None:
            return False
        details = block[2]
        if number == 19:
            # Original history test dereferences the absent tail on the bad base.
            # Accept only that exact no-tail symptom, not arbitrary TypeErrors.
            if not all(value in details for value in ("Cannot read properties of null (reading 'props')", 'TypeError', 'ERR_TEST_FAILURE')):
                return False
        elif not all(value in details for value in ('ERR_ASSERTION', 'AssertionError')):
            return False
    return True


def script_for(source):
    script = TEST.read_text(encoding='utf-8')
    anchor = "readFileSync(bundle, 'utf8')"
    if script.count(anchor) != 1:
        raise ValueError('Expected one original bundle-read boundary')
    return script.replace(anchor, json.dumps(source, ensure_ascii=True))


def input_paths(node, evidence):
    paths = evidence.input_paths(node)
    paths.update([Path(__file__).resolve(), HERE / 'test_validate_reviewed_web_empty.py', TEST,
                  CANDIDATE, REPO / 'runtime/patches' / ORIGINAL,
                  REPO / 'runtime/tests/web-empty-reply-notice.test.mjs'])
    return paths


def validate(common, evidence, prefix, node, work, timeout):
    chain = common.load_chain()
    rt = chain.load_rtbuild(REPO)
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    ports[ORIGINAL] = CANDIDATE
    overlay = {}
    predecessors = chain.walk(rt, REPO, prefix, 'ohos', ports=ports, strict_ports=True,
                              stop_before=ORIGINAL, overlay_out=overlay)
    source = overlay.get(REL)
    if source is None:
        source = (prefix / REL).read_text(encoding='utf-8')
    parsed = rt.parse_unified_diff(CANDIDATE.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != REL or not parsed[0][1]:
        raise ValueError('Expected one nonempty chat candidate target')
    fixed = rt.apply_hunks(source, parsed[0][1], CANDIDATE.name)
    arms = {}
    for name, text in [('baseline', source), ('fixed', fixed)]:
        private = work / name
        private.mkdir(parents=True, exist_ok=True)
        if not private.resolve().is_relative_to(work.resolve()):
            raise ValueError('Private work escapes work directory')
        run = common.execute(node, script_for(text), prefix, private, timeout)
        run['factoryEvidence'] = factory_evidence(run, text)
        arms[name] = run
    return {'candidate': str(CANDIDATE), 'candidateSha256': evidence.sha(CANDIDATE),
            'test': str(TEST), 'testSha256': evidence.sha(TEST), 'predecessors': predecessors,
            'beforeModuleSha256': hashlib.sha256(source.encode()).hexdigest(),
            'afterModuleSha256': hashlib.sha256(fixed.encode()).hexdigest(), 'arms': arms,
            'passed': all(run['factoryEvidence']['passed'] for run in arms.values())
            and baseline_accepted(common, arms['baseline']) and common.accepted(arms['fixed'], 23)}


def main(argv=None):
    common = load('web_empty_common', HERE / 'validate-reviewed-ui.py')
    evidence = load('web_empty_inputs', HERE / 'validate-reviewed-llm.py')
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'report', 'work-dir'):
        parser.add_argument('--' + name, type=common.absolute, required=True)
    parser.add_argument('--timeout', type=float, default=60)
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve()
    work, report = args.work_dir.resolve(), args.report.resolve()
    if args.timeout <= 0 or work.is_relative_to(prefix) or report.is_relative_to(prefix):
        parser.error('Positive timeout and external work/report required')
    doc = {'schema': 1, 'repo': str(REPO), 'prefix': str(prefix), 'passed': False,
           'proofScope': '23 original projection/summary aria/tail/fold/stop/fail/late-reply cases in complete shipped factory; React/slot adapters, no browser DOM/subscription/device proof'}
    paths = {Path(__file__).resolve(), node}
    before = None
    try:
        paths = input_paths(node, evidence)
        doc['inputsBefore'] = evidence.snapshot_inputs(paths)
        if any('sha256' not in value for value in doc['inputsBefore'].values()):
            raise ValueError('Missing/unreadable input')
        before_hash, before = common.fingerprint(prefix)
        doc['prefixBeforeSha256'] = before_hash
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires clean alpha.2 prefix')
        doc['dshVersion'] = version
        work.mkdir(parents=True, exist_ok=True)
        doc['result'] = validate(common, evidence, prefix, node, work, args.timeout)
    except (Exception, SystemExit) as error:
        doc['error'] = str(error)
    finally:
        try:
            after_paths = input_paths(node, evidence)
        except (Exception, SystemExit) as error:
            after_paths = paths
            doc['inputEnumerationError'] = str(error)
        doc['inputsAfter'] = evidence.snapshot_inputs(paths | after_paths)
        doc['inputsUnchanged'], doc['changedInputs'] = evidence.compare_inputs(doc.get('inputsBefore', {}), doc['inputsAfter'])
        if doc.get('inputEnumerationError'):
            doc['inputsUnchanged'] = False
        try:
            after_hash, after = common.fingerprint(prefix)
            doc['prefixAfterSha256'] = after_hash
            doc['prefixUnchanged'] = before is not None and before == after
            doc['changedPaths'] = [] if before is None else [p for p in sorted(before.keys() | after.keys()) if before.get(p) != after.get(p)]
        except (Exception, SystemExit) as error:
            doc['prefixUnchanged'] = False
            doc['prefixCheckError'] = str(error)
    doc['passed'] = (not doc.get('error') and doc['inputsUnchanged'] and doc['prefixUnchanged']
                     and doc.get('result', {}).get('passed', False))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': doc['passed'], 'inputsUnchanged': doc['inputsUnchanged'],
                      'prefixUnchanged': doc['prefixUnchanged'], 'report': str(report)}))
    return 0 if doc['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
