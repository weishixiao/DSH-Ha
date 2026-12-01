#!/usr/bin/env python3
"""Persistent BOM public-nine-test plan using full root strict overlay in memory.

No map registration or prefix writes. The local repository and explicit port map select the candidate.
Run only against an exclusive clean alpha.2 prefix. POSIX uses real LocalFS;
Windows requires exact-lock Koffi and its matching native optional package.
Windows x64 native behavior was independently demonstrated this migration round;
this validator reports only the platform actually exercised by its caller.
Baseline and missing-replace negative controls must fail exact byte assertions.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import unquote
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
ORIGINAL = 'zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-str-editor-bom.diff'
REL = 'node_modules/@deepseek-ai/dsh-tool-str-replace-editor/lib/index.js'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def byte_failures(common, run, numbers):
    if not common.accepted(run, 9, len(numbers)):
        return False
    out = run.get('stdout', '')
    if re.findall(r'^not ok (\d+) - ', out, re.MULTILINE) != [str(n) for n in numbers]:
        return False
    if any(s in out + run.get('stderr', '') for s in ('unhandledRejection', 'uncaughtException', 'LOADER_HOOK_MISS')):
        return False
    titles = {1: 'BOM replacement', 2: 'BOM insertion', 5: 'double BOM replacement',
              6: 'double BOM insertion', 7: 'explicit FEFF replacement remains content'}
    for n in numbers:
        block = re.search(r'^not ok ' + str(n) + ' - ' + re.escape(titles[n])
                          + r'\r?\n(.*?)(?=^  \.\.\.)', out, re.MULTILINE | re.DOTALL)
        if block is None or any(s not in block[1] for s in ('ERR_ASSERTION', 'AssertionError', 'deepStrictEqual')):
            return False
    return True


def memory_script(prefix, overlay, test):
    normalize = lambda url: unquote(url).casefold() if os.name == 'nt' else unquote(url)
    modules = {normalize((prefix / rel).as_uri()): text for rel, text in overlay.items()
               if rel.endswith(('.js', '.mjs'))}
    wanted = normalize((prefix / REL).as_uri())
    return ("import { registerHooks } from 'node:module';const modules=" + json.dumps(modules, ensure_ascii=True)
            + ';const wanted=' + json.dumps(wanted) + ';let hits=0;\n'
            + "registerHooks({load(url,ctx,next){const decoded=decodeURIComponent(url);const key=process.platform==='win32'?decoded.toLowerCase():decoded;"
              "if(Object.hasOwn(modules,key)){if(key===wanted)hits++;return {format:'module',shortCircuit:true,source:modules[key]};}return next(url,ctx);}});\n"
            + 'await import(' + json.dumps(test.as_uri()) + ');\n'
            + "process.on('exit',()=>{if(hits!==1){console.error('LOADER_HOOK_MISS',hits);process.exitCode=1;}});\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    def absolute(value):
        p = Path(value)
        if not p.is_absolute():
            raise argparse.ArgumentTypeError('Absolute path required')
        return p
    for name in ('prefix', 'node', 'report', 'work-dir'):
        parser.add_argument('--' + name, type=absolute, required=True)
    parser.add_argument('--timeout', type=float, default=90)
    args = parser.parse_args(argv)
    repo, prefix = REPO, args.prefix.resolve(strict=True)
    node = args.node.resolve(strict=True)
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0 or work.is_relative_to(prefix) or report.is_relative_to(prefix):
        parser.error('Positive timeout and external work/report required')
    ports_dir = repo / 'runtime/sources/deepseek-harness/patches-alpha2'
    common = load('bom_common', ports_dir / 'validate-reviewed-ui.py')
    chain = load('bom_chain', ports_dir / 'list-patch-drift.py')
    doc = {'schema': 1, 'repo': str(repo), 'prefix': str(prefix), 'passed': False,
           'proofScope': 'Original nine public Context/ToolRuntime/native executor/LocalFS tests; no Agent, model, remote, Android or device proof'}
    before_hash, before = common.fingerprint(prefix)
    doc['prefixBeforeSha256'] = before_hash
    try:
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires clean alpha.2 prefix')
        rt = chain.load_rtbuild(repo)
        ports = chain.load_ports(ports_dir / 'port-map.txt', repo)
        candidate = ports[ORIGINAL]
        doc['candidate'] = str(candidate)
        overlay = {}
        rows = chain.walk(rt, repo, prefix, 'ohos', ports=ports, strict_ports=True,
                          stop_before=ORIGINAL, overlay_out=overlay)
        raw = overlay.get(REL)
        if raw is None:
            raw = (prefix / REL).read_text(encoding='utf-8')
        parsed = rt.parse_unified_diff(candidate.read_text(encoding='utf-8'))
        if len(parsed) != 1 or parsed[0][0] != REL or len(parsed[0][1]) != 4:
            raise ValueError('Requires all four BOM hunks')
        fixed = rt.apply_hunks(raw, parsed[0][1], candidate.name)
        anchor = 'bom + before.slice(0, offset) + newValue + before.slice(offset + oldValue.length)'
        if fixed.count(anchor) != 1:
            raise ValueError('Missing or ambiguous replace writeback expression')
        negative = fixed.replace(anchor, 'before.slice(0, offset) + newValue + before.slice(offset + oldValue.length)', 1)
        test = HERE / 'reviewed-editor-bom.test.mjs'
        original_test = repo / 'runtime/tests/str-editor-bom.test.mjs'
        doc.update(predecessors=rows, dshVersion=version,
                   originalTestSha256=hashlib.sha256(original_test.read_bytes()).hexdigest(),
                   candidateSha256=hashlib.sha256(candidate.read_bytes()).hexdigest(),
                   test=str(test), testSha256=hashlib.sha256(test.read_bytes()).hexdigest(),
                   beforeModuleSha256=hashlib.sha256(raw.encode()).hexdigest(),
                   afterModuleSha256=hashlib.sha256(fixed.encode()).hexdigest())
        runs = {}
        for name, source in [('baseline', raw), ('fixed', fixed), ('missingReplaceWriteback', negative)]:
            private = work / name
            private.mkdir(parents=True, exist_ok=True)
            if not private.resolve().is_relative_to(work.resolve()):
                raise ValueError('Case work escapes work directory')
            runs[name] = common.execute(node, memory_script(prefix, {**overlay, REL: source}, test), prefix, private, args.timeout)
        doc['runs'] = runs
        doc['behaviorPassed'] = (byte_failures(common, runs['baseline'], [1, 2, 5, 6, 7])
                                 and common.accepted(runs['fixed'], 9)
                                 and byte_failures(common, runs['missingReplaceWriteback'], [1, 5, 7]))
    except (Exception, SystemExit) as error:
        doc['error'] = str(error)
    finally:
        after_hash, after = common.fingerprint(prefix)
        doc['prefixAfterSha256'] = after_hash
        doc['prefixUnchanged'] = before == after
        doc['changedPaths'] = [p for p in sorted(before.keys() | after.keys()) if before.get(p) != after.get(p)]
    doc['passed'] = not doc.get('error') and doc['prefixUnchanged'] and doc.get('behaviorPassed', False)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
    print(json.dumps({'passed': doc['passed'], 'prefixUnchanged': doc['prefixUnchanged'], 'report': str(report)}))
    return 0 if doc['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
