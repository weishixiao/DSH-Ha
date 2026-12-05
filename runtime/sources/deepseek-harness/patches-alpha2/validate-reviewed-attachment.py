#!/usr/bin/env python3
"""Read-only attachment port fidelity: original-helper reference/fixed/negatives.

The unpatched alpha.2 module has no helper. Baseline therefore injects the
unaltered original patch's helper into its strict predecessor module in memory;
this is a port-fidelity reference, not evidence of an upstream bug. Two negative
controls remove serialization or add failure unlink. Real FS lives only in work.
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
ORIGINAL = 'ohos-attachment-publication.diff'
REL = 'node_modules/@deepseek-ai/dsh-attachment-local/lib/index.js'
TEST = HERE / 'reviewed-attachment-publication.test.mjs'


def load_common():
    spec = importlib.util.spec_from_file_location('reviewed_attachment_common', HERE / 'validate-reviewed-ui.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def original_helper(rt):
    parsed = rt.parse_unified_diff((REPO / 'runtime/patches' / ORIGINAL).read_text(encoding='utf-8'))
    additions = parsed[0][1][0][1]
    start = additions.index('// OpenHarmony has no no-replace link publication;')
    end = additions.index('//#region lib/types/compression-limiter.js', start)
    helper = additions[start:end]
    if helper.count('async function publishOhosExclusive(') != 1:
        raise ValueError('Original helper extraction changed')
    return helper


def reference_source(raw, helper):
    if 'async function publishOhosExclusive(' in raw:
        raise ValueError('Predecessor already contains helper')
    return raw + '\n' + helper


def negative_sources(fixed):
    wait = 'if (previous) await previous;'
    write = 'await output.writeFile(buffer.subarray(0, bytesRead));'
    if fixed.count(wait) != 1 or fixed.count(write) != 1:
        raise ValueError('Negative-control anchors changed')
    return {
        'withoutSerialization': fixed.replace(wait, '/* negative control: omit predecessor wait */'),
        'unlinkOnFailure': fixed.replace(write, 'try { ' + write + ' } catch (error) { await unlink(target); throw error; }'),
    }


def script_for(prefix, overlay, fixture):
    modules = {unquote((prefix / rel).as_uri()).casefold(): text for rel, text in overlay.items()
               if rel.endswith(('.js', '.mjs'))}
    wanted = unquote((prefix / REL).as_uri()).casefold()
    modules[wanted] += '\nexport { publishOhosExclusive, ohosPublications };\n'
    return ("import { registerHooks } from 'node:module';\nconst modules=" + json.dumps(modules, ensure_ascii=True)
            + ';const wanted=' + json.dumps(wanted) + ';let hits=0;\n'
            + "registerHooks({load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();"
              "if(Object.hasOwn(modules,key)){if(key===wanted)hits++;return {format:'module',shortCircuit:true,source:modules[key]};}return next(url,ctx);}});\n"
            + 'globalThis.__reviewedAttachment=await import(' + json.dumps((prefix / REL).as_uri()) + ');\n'
            + "process.on('exit',()=>{if(hits!==1){console.error('LOADER_HOOK_MISS',hits);process.exitCode=1;}});\n"
            + fixture.read_text(encoding='utf-8'))


def negative_accepted(run, number, message):
    if run.get('exitCode') != 1:
        return False
    counts = run.get('counts', {})
    failures = 1 if number == 5 else 2
    if counts != {'tests': 6, 'pass': 6 - failures, 'fail': failures,
                  'skipped': 0, 'cancelled': 0, 'todo': 0}:
        return False
    out = run.get('stdout', '')
    failed_numbers = re.findall(r'^not ok (\d+) - ', out, re.MULTILINE)
    if failed_numbers != (['5'] if number == 5 else ['4', '6']):
        return False
    if any(marker in out + run.get('stderr', '') for marker in ('unhandledRejection', 'uncaughtException', 'LOADER_HOOK_MISS')):
        return False
    block = re.search(r'^not ok ' + str(number) + r' - [^\n]+\n(.*?)(?=^  \.\.\.)', out, re.MULTILINE | re.DOTALL)
    return block is not None and message in block[1] and 'ERR_ASSERTION' in block[1] and 'AssertionError' in block[1]


def validate(common, prefix, node, work, timeout):
    chain = common.load_chain()
    rt = chain.load_rtbuild(REPO)
    ports = chain.load_ports(HERE / 'port-map.txt', REPO)
    candidate = ports[ORIGINAL]
    overlay = {}
    predecessors = chain.walk(rt, REPO, prefix, 'ohos', ports=ports, strict_ports=True,
                              stop_before=ORIGINAL, overlay_out=overlay)
    raw = overlay.get(REL)
    if raw is None:
        raw = (prefix / REL).read_text(encoding='utf-8')
    parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
    if len(parsed) != 1 or parsed[0][0] != REL or len(parsed[0][1]) != 3:
        raise ValueError('Expected all three attachment hunks under one target')
    fixed = rt.apply_hunks(raw, parsed[0][1], candidate.name)
    sources = {'referenceOriginalHelper': reference_source(raw, original_helper(rt)), 'fixed': fixed,
               **negative_sources(fixed)}
    runs = {}
    for name, source in sources.items():
        case_work = work / name
        case_work.mkdir(parents=True, exist_ok=True)
        if not case_work.resolve().is_relative_to(work.resolve()):
            raise ValueError('Case work escapes private work')
        script = "process.env.REVIEWED_ATTACHMENT_WORK=" + json.dumps(str(case_work)) + ';\n'
        script += script_for(prefix, {**overlay, REL: source}, TEST)
        runs[name] = common.execute(node, script, prefix, case_work, timeout)
    passed = (common.accepted(runs['referenceOriginalHelper'], 6) and common.accepted(runs['fixed'], 6)
              and negative_accepted(runs['withoutSerialization'], 5, 'second publisher must wait before link')
              and negative_accepted(runs['unlinkOnFailure'], 6, 'replacement'))
    return {'candidate': str(candidate), 'candidateSha256': hashlib.sha256(candidate.read_bytes()).hexdigest(),
            'test': str(TEST), 'testSha256': hashlib.sha256(TEST.read_bytes()).hexdigest(),
            'beforeModuleSha256': hashlib.sha256(raw.encode()).hexdigest(),
            'afterModuleSha256': hashlib.sha256(fixed.encode()).hexdigest(),
            'originalHelperSha256': hashlib.sha256(original_helper(rt).encode()).hexdigest(),
            'predecessors': predecessors, 'runs': runs, 'passed': passed}


def main(argv=None):
    common = load_common()
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'report', 'work-dir'):
        parser.add_argument('--' + name, type=common.absolute, required=True)
    parser.add_argument('--timeout', type=float, default=90)
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve(strict=True)
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0 or report.is_relative_to(prefix) or work.is_relative_to(prefix):
        parser.error('Positive timeout and work/report outside prefix required')
    doc = {'schema': 1, 'prefix': str(prefix), 'repo': str(REPO), 'passed': False,
           'proofScope': 'Original helper port fidelity and six real FS contracts with controlled link denial; no atomic visibility, public store integration, cross-process or device proof'}
    before_hash, before = common.fingerprint(prefix)
    doc['prefixBeforeSha256'] = before_hash
    try:
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires pristine alpha.2 prefix')
        doc['dshVersion'] = version
        work.mkdir(parents=True, exist_ok=True)
        doc['result'] = validate(common, prefix, node, work, args.timeout)
    except (Exception, SystemExit) as error:
        doc['error'] = str(error)
    finally:
        after_hash, after = common.fingerprint(prefix)
        doc['prefixAfterSha256'] = after_hash
        doc['prefixUnchanged'] = before == after
        doc['changedPaths'] = [p for p in sorted(before.keys() | after.keys()) if before.get(p) != after.get(p)]
    doc['passed'] = not doc.get('error') and doc['prefixUnchanged'] and doc.get('result', {}).get('passed', False)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': doc['passed'], 'prefixUnchanged': doc['prefixUnchanged'], 'report': str(report)}))
    return 0 if doc['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
