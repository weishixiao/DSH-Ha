#!/usr/bin/env python3
"""Four strict LLM usage/replay contracts with immutable-input and hook evidence.

Synthetic loopback HTTP/SDK events traverse shipped adapters, BlockAssembler and
bridge ledger. No provider credentials. Prefix is read-only; work/report external.
Explicit candidates are substituted in series without changing the port map.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
HOOK_MARKER = 'DSH_REVIEWED_LLM_HOOK_V1 '
CASES = {
    'messages': ('messages-usage-evidence.diff', 'reviewed-messages-usage-evidence-alpha2.diff', 'reviewed-messages-usage.test.mjs', 2),
    'piai': ('piai-usage-evidence.diff', 'reviewed-piai-usage-evidence-alpha2.diff', 'reviewed-piai-usage.test.mjs', 3),
    'bedrock': ('piai-bedrock-usage-evidence.diff', 'reviewed-piai-bedrock-usage-evidence-alpha2.diff', 'reviewed-bedrock-usage.test.mjs', 1),
    'empty': ('empty-tool-name-replay.diff', 'empty-tool-name-replay-reviewed-alpha2.diff', 'reviewed-empty-replay.test.mjs', 2),
}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def snapshot_inputs(paths):
    result = {}
    for path in sorted(set(paths)):
        try:
            result[str(path)] = {'sha256': sha(path)}
        except OSError as error:
            result[str(path)] = {'error': type(error).__name__}
    return result


def compare_inputs(before, after):
    changed = [key for key in sorted(before.keys() | after.keys()) if before.get(key) != after.get(key)]
    valid = not changed and all('sha256' in value for value in before.values())
    return valid, changed


def input_paths(node):
    # Bind all original diffs and mapped candidate files, not merely map names:
    # walk reads them anew for each stop point and full contents affect overlays.
    paths = {Path(__file__).resolve(), HERE / 'test_validate_reviewed_llm.py',
             HERE / 'validate-reviewed-ui.py', HERE / 'list-patch-drift.py',
             REPO / 'runtime/lib/rtbuild.py', HERE / 'port-map.txt',
             REPO / 'runtime/patches/series', REPO / 'runtime/patches/pins.json',
             REPO / 'runtime/bridge/dsh-go-bridge/lib/usage.js', node}
    paths.update((REPO / 'runtime/patches').glob('*.diff'))
    for original, candidate, fixture, _ in CASES.values():
        paths.update([REPO / 'runtime/patches' / original, HERE / candidate, HERE / fixture])
    for line in (HERE / 'port-map.txt').read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if line and not line.startswith('#'):
            if line.count('=') != 1:
                raise ValueError('Invalid input port map row')
            paths.add((HERE / line.split('=', 1)[1].strip()).resolve())
    return paths


def baseline_accepted(common, key, run):
    count = CASES[key][3]
    if not common.accepted(run, count, count):
        return False
    out = run.get('stdout', '')
    if re.findall(r'^not ok (\d+) - ', out, re.MULTILINE) != [str(i) for i in range(1, count + 1)]:
        return False
    if any(marker in out + run.get('stderr', '') for marker in ('unhandledRejection', 'uncaughtException', 'LOADER_HOOK_MISS', 'MODULE_NOT_FOUND')):
        return False
    expected = {
        'messages': [(1, 'incremental usage chunks', 'ERR_ASSERTION'), (2, 'DeepSeek Messages expected a JSON object', 'MALFORMED_RESPONSE')],
        'piai': [(1, 'every usage chunk carries reported evidence', 'ERR_ASSERTION'), (2, 'cacheReadTokens', 'ERR_ASSERTION'), (3, 'undefined', 'ERR_ASSERTION')],
        'bedrock': [(1, 'cacheReadTokens', 'ERR_ASSERTION')],
        'empty': [(1, "'error' !== 'stop'", 'ERR_ASSERTION'), (2, 'Synthetic receiver rejects empty tool names.', 'INVALID_REQUEST')],
    }[key]
    for number, message, code in expected:
        block = re.search(r'^not ok ' + str(number) + r' - [^\n]+\n(.*?)(?=^  \.\.\.)', out, re.MULTILINE | re.DOTALL)
        if block is None or message not in block[1] or code not in block[1]:
            return False
    return True


def normalize_url(url):
    decoded = unquote(url)
    return decoded.lower() if sys.platform == 'win32' else decoded


def module_sources(prefix, overlay):
    return {normalize_url((prefix / rel).as_uri()): text for rel, text in overlay.items()
            if rel.endswith(('.js', '.mjs', '.cjs'))}


def memory_script(prefix, overlay, test, targets):
    modules = module_sources(prefix, overlay)
    wanted = [normalize_url((prefix / rel).as_uri()) for rel in targets]
    return ("import {registerHooks} from 'node:module';import {createHash} from 'node:crypto';\nconst modules="
            + json.dumps(modules, ensure_ascii=True) + ';const wanted=' + json.dumps(wanted)
            + ';const hits=Object.fromEntries(wanted.map(key=>[key,0]));const loaded=[];\n'
            + "registerHooks({load(url,ctx,next){const d=decodeURIComponent(url),key=process.platform==='win32'?d.toLowerCase():d;"
              "if(!Object.hasOwn(modules,key))return next(url,ctx);"
              "const original=next(url,ctx);const format=original.format;"
              "if(format!=='module'&&format!=='commonjs')throw Error('Unsupported overlay format '+format);"
              "if(Object.hasOwn(hits,key))hits[key]++;"
              "loaded.push({url,key,format,sha256:createHash('sha256').update(modules[key],'utf8').digest('hex')});"
              "return {...original,format,shortCircuit:true,source:modules[key]};}});\n"
            + "process.on('exit',()=>{const valid=wanted.every(key=>hits[key]===1);"
              "console.log(" + json.dumps(HOOK_MARKER) + "+JSON.stringify({schema:1,hits,loaded}));"
              "if(!valid){console.error('LOADER_HOOK_MISS',JSON.stringify(hits));process.exitCode=1;}});\n"
            + 'await import(' + json.dumps(test.as_uri()) + ');')


def parse_hook_evidence(run, prefix, overlay, targets):
    lines = [line for line in run.get('stdout', '').splitlines() if line.startswith(HOOK_MARKER)]
    if len(lines) != 1:
        return {'passed': False, 'error': 'Expected exactly one machine hook marker'}
    try:
        evidence = json.loads(lines[0][len(HOOK_MARKER):])
        modules = module_sources(prefix, overlay)
        wanted = [normalize_url((prefix / rel).as_uri()) for rel in targets]
        if evidence.get('schema') != 1 or evidence.get('hits') != {key: 1 for key in wanted}:
            raise ValueError('Target hook missing or duplicate')
        loaded = evidence.get('loaded')
        if not isinstance(loaded, list) or not loaded:
            raise ValueError('No loaded overlay records')
        target_counts = {key: 0 for key in wanted}
        for item in loaded:
            key = normalize_url(item['url'])
            if key != item['key'] or key not in modules:
                raise ValueError('Unexpected overlay URL')
            if item['format'] not in ('module', 'commonjs'):
                raise ValueError('Unexpected overlay format')
            if item['sha256'] != hashlib.sha256(modules[key].encode()).hexdigest():
                raise ValueError('Loaded overlay source hash differs')
            if key in target_counts:
                target_counts[key] += 1
        if target_counts != {key: 1 for key in wanted}:
            raise ValueError('Target loaded records missing or duplicate')
        return {'passed': True, **evidence}
    except (ValueError, KeyError, TypeError) as error:
        return {'passed': False, 'error': str(error)}


def validate(common, prefix, node, work, timeout):
    chain = common.load_chain()
    rt = chain.load_rtbuild(REPO)
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    reviewed = {cfg[0]: HERE / cfg[1] for cfg in CASES.values()}
    for path in reviewed.values():
        if not path.is_file():
            raise ValueError('Missing explicit reviewed candidate ' + str(path))
    ports.update(reviewed)
    rows = []
    for key, (original, _, testname, count) in CASES.items():
        overlay = {}
        predecessors = chain.walk(rt, REPO, prefix, 'ohos', ports=ports, strict_ports=True,
                                  stop_before=original, overlay_out=overlay)
        candidate = reviewed[original]
        parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
        targets = [rel for rel, _ in parsed]
        if not parsed or len(set(targets)) != len(targets) or any(not hs for _, hs in parsed):
            raise ValueError('Empty/repeated candidate target')
        for rel, _ in parsed:
            if rel not in overlay:
                overlay[rel] = (prefix / rel).read_text(encoding='utf-8')
        fixed = dict(overlay)
        for rel, hs in parsed:
            fixed[rel] = rt.apply_hunks(fixed[rel], hs, candidate.name)
        test = HERE / testname
        arms = {}
        for label, state in [('baseline', overlay), ('fixed', fixed)]:
            private = work / key / label
            private.mkdir(parents=True, exist_ok=True)
            if not private.resolve().is_relative_to(work.resolve()):
                raise ValueError('Work child escapes private directory')
            run = common.execute(node, memory_script(prefix, state, test, targets), prefix, private, timeout)
            run['hookEvidence'] = parse_hook_evidence(run, prefix, state, targets)
            arms[label] = run
        rows.append({'name': key, 'original': original, 'candidate': str(candidate), 'candidateSha256': sha(candidate),
                     'test': str(test), 'testSha256': sha(test), 'predecessors': predecessors,
                     'beforeModuleSha256': {rel: hashlib.sha256(overlay[rel].encode()).hexdigest() for rel in targets},
                     'afterModuleSha256': {rel: hashlib.sha256(fixed[rel].encode()).hexdigest() for rel in targets},
                     'arms': arms, 'passed': all(run['hookEvidence']['passed'] for run in arms.values())
                     and baseline_accepted(common, key, arms['baseline']) and common.accepted(arms['fixed'], count)})
    return rows


def main(argv=None):
    common = load('reviewed_llm_common', HERE / 'validate-reviewed-ui.py')
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'report', 'work-dir'):
        parser.add_argument('--' + name, type=common.absolute, required=True)
    parser.add_argument('--timeout', type=float, default=60)
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve()
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0 or work.is_relative_to(prefix) or report.is_relative_to(prefix):
        parser.error('Positive timeout and external work/report required')
    doc = {'schema': 2, 'prefix': str(prefix), 'repo': str(REPO), 'passed': False,
           'proofScope': 'Synthetic loopback/SDK transport through real adapters, BlockAssembler and ledger; no paid provider, credentials, Agent or device proof'}
    paths = {Path(__file__).resolve(), node}
    before = None
    try:
        paths = input_paths(node)
        doc['inputsBefore'] = snapshot_inputs(paths)
        if any('sha256' not in value for value in doc['inputsBefore'].values()):
            raise ValueError('Input file missing or unreadable')
        before_hash, before = common.fingerprint(prefix)
        doc['prefixBeforeSha256'] = before_hash
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires clean alpha.2 prefix')
        doc['dshVersion'] = version
        work.mkdir(parents=True, exist_ok=True)
        doc['results'] = validate(common, prefix, node, work, args.timeout)
    except (Exception, SystemExit) as error:
        doc['error'] = str(error)
    finally:
        try:
            after_paths = input_paths(node)
        except (Exception, SystemExit) as error:
            after_paths = paths
            doc['inputEnumerationError'] = str(error)
        doc['inputsAfter'] = snapshot_inputs(paths | after_paths)
        doc['inputsUnchanged'], doc['changedInputs'] = compare_inputs(doc.get('inputsBefore', {}), doc['inputsAfter'])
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
    doc['passed'] = (not doc.get('error') and doc['prefixUnchanged'] and doc['inputsUnchanged']
                     and len(doc.get('results', [])) == 4 and all(row['passed'] for row in doc['results']))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': doc['passed'], 'prefixUnchanged': doc['prefixUnchanged'],
                      'inputsUnchanged': doc['inputsUnchanged'], 'report': str(report)}))
    return 0 if doc['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
