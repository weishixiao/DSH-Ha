#!/usr/bin/env python3
"""Finite OHOS PM04–07 transaction acceptance; strict memory overlay, no prefix writes.
Four absolute paths required. Work/report must be outside the runtime prefix.
Same-layer wrong-root and missing-reconcile negatives must fail real live-state restoration.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
CASES = {
 'zzzzzzzzzzzzz-ohos-plugin-install-refusal.diff': 'zzzzzzzzzzzzzz-ohos-plugin-install-refusal-alpha2.diff',
 'zzzzzzzzzzzzzz-ohos-plugin-packages.diff': 'zzzzzzzzzzzzzzz-ohos-plugin-packages-alpha2.diff',
 'ohos-plugin-hmr-transaction.diff': 'ohos-plugin-hmr-transaction-alpha2.diff',
 'ohos-plugin-remove-rollback.diff': 'ohos-plugin-remove-rollback-alpha2.diff',
}
FIXTURE = HERE / 'reviewed-ohos-pm-rollback.test.mjs'
OPERATIONS_FIXTURE = HERE / 'reviewed-ohos-pm-operations.test.mjs'
OPERATIONS = 'node_modules/@deepseek-ai/dsh-plugin-manager/lib/types/operations.js'
MANAGER = 'node_modules/@deepseek-ai/dsh-plugin-manager/lib/index.js'
BOOT = 'node_modules/@deepseek-ai/dsh-app-boot/lib/index.js'
CLI = 'node_modules/@deepseek-ai/dsh/lib/profile-boot-B4GGRkBK.js'
TARGETS = {MANAGER, BOOT, CLI, OPERATIONS}
ROLLBACK_TEST = 'real running service mutation is restored only by the rollback reconcile call'
RECONCILE = 'result.warnings = await this.configure(() => reconcileProfilePatches(this.ownerContext[Symbol.for("cordis.root")], previousPatches, "dsh", previousActiveIds));'


def load(path, name='reviewed_pm_chain'):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def fingerprint(prefix):
    files = {p.relative_to(prefix).as_posix(): sha(p) for p in sorted(prefix.rglob('*')) if p.is_file()}
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(), files


def inputs(node):
    chain = load(HERE / 'list-patch-drift.py')
    paths = {Path(__file__).resolve(), node, FIXTURE, OPERATIONS_FIXTURE,
             HERE / 'list-patch-drift.py', HERE / 'port-map.txt', REPO / 'runtime/lib/rtbuild.py',
             REPO / 'runtime/patches/series', REPO / 'runtime/patches/pins.json'}
    paths.update((REPO / 'runtime/patches').glob('*.diff'))
    paths.update(chain.load_ports(HERE / 'port-map.txt', REPO).values())
    paths.update(HERE / name for name in CASES.values())
    return {str(p): sha(p) for p in sorted(paths)}


def environment():
    allowed = {'PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP', 'LANG', 'LC_ALL'}
    return {k: v for k, v in os.environ.items() if k.upper() in allowed}


def counts(output):
    result = {}
    for key in ('tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'):
        matches = re.findall(r'^# ' + key + r' (\d+)\s*$', output, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError('Missing/duplicate TAP count: ' + key)
        result[key] = int(matches[0])
    return result


def accepted(run, negative=False):
    fails = int(negative)
    return (not run.get('error') and run.get('exitCode') == fails
            and run.get('moduleHookHits') == {'manager': 1, 'boot': 1}
            and run.get('profileRecovery') == {'loadProfile': 2, 'loadProfileDirectory': 1, 'total': 3}
            and run.get('counts') == {'tests': 4, 'pass': 4-fails, 'fail': fails, 'cancelled': 0, 'skipped': 0, 'todo': 0}
            and run.get('failedTests') == ([ROLLBACK_TEST] if negative else []))


def negative_source(source, arm):
    if source.count(RECONCILE) != 1:
        raise ValueError('Rollback call must occur exactly once')
    replacement = ('// negative: rollback reconcile omitted' if arm == 'missing-reconcile' else
                   RECONCILE.replace('this.ownerContext[Symbol.for("cordis.root")]', 'this.ownerContext.root'))
    return source.replace(RECONCILE, replacement, 1)


def script_for(prefix, overlay, work):
    modules = {}
    for rel, text in overlay.items():
        if not rel.endswith(('.js','.mjs','.cjs')): continue
        if rel == BOOT: text += '\nexport { linkedProfileRoots };\n'
        modules[unquote((prefix / rel).as_uri()).casefold()] = {'format':'commonjs' if rel.endswith('.cjs') else 'module','source':text}
    wanted = {label:unquote((prefix / rel).as_uri()).casefold() for label,rel in [('manager',MANAGER),('boot',BOOT)]}
    return ("import {registerHooks} from 'node:module';const modules="+json.dumps(modules)+";const wanted="+json.dumps(wanted)+";const hits={manager:0,boot:0};const loaded=[];"
       +"registerHooks({load(url,c,next){const k=decodeURIComponent(url).toLowerCase();if(modules[k]){loaded.push(k);for(const [n,u] of Object.entries(wanted))if(u===k)hits[n]++;return {...modules[k],shortCircuit:true}}return next(url,c)}});"
       +'process.env.REVIEWED_PM_PREFIX='+json.dumps(str(prefix))+';process.env.REVIEWED_PM_WORK='+json.dumps(str(work))+';'
       +'await import('+json.dumps(FIXTURE.as_uri())+');'
       +"process.on('exit',()=>{console.log('# REVIEWED_PM_HOOK '+JSON.stringify({moduleHookHits:hits,loadedOverlayUrls:loaded}));if(hits.manager!==1||hits.boot!==1)process.exitCode=1});")


def operations_script(prefix, source, work):
    return ("globalThis[Symbol.for('dsh.reviewed.pm.operations')]={source:" + json.dumps(source) + "};"
            + 'process.env.REVIEWED_PM_PREFIX=' + json.dumps(str(prefix)) + ';'
            + 'process.env.REVIEWED_PM_WORK=' + json.dumps(str(work)) + ';'
            + 'await import(' + json.dumps(OPERATIONS_FIXTURE.as_uri()) + ');')


def accepted_operations(run, source):
    evidence = run.get('operations', {})
    return (not run.get('error') and run.get('exitCode') == 0
            and run.get('counts') == {'tests': 3, 'pass': 3, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 0}
            and evidence.get('operationsHits') == 24 and evidence.get('cliHits') == 12
            and evidence.get('sourceSha256') == hashlib.sha256(source.encode()).hexdigest()
            and evidence.get('realWrites') == 0 and evidence.get('realSubprocesses') == 0
            and evidence.get('controlledBoundaries') == ['filesystem', 'profile lock/init', 'execa'])


def execute(node, script, work, timeout, syntax=False, operations=False):
    argv = [str(node), *(['--check'] if syntax else ['--test-reporter=tap']), '--input-type=module', '-']
    try:
        run = subprocess.run(argv, input=script, encoding='utf-8', errors='replace', capture_output=True,
                             cwd=work, env=environment(), timeout=timeout)
        result = {'argv': argv, 'scriptSha256': hashlib.sha256(script.encode()).hexdigest(),
                  'exitCode': run.returncode, 'stdout': run.stdout, 'stderr': run.stderr}
        if not syntax:
            try:
                result['counts'] = counts(run.stdout)
                if operations:
                    evidence = re.findall(r'^(?:# )+REVIEWED_PM_OPERATIONS (.+)$', run.stdout, re.MULTILINE)
                    if len(evidence) != 1:
                        raise ValueError('Missing/duplicate public operations evidence')
                    result['operations'] = json.loads(evidence[0])
                    return result
                evidence = re.findall(r'^# REVIEWED_PM_HOOK (.+)$', run.stdout, re.MULTILINE)
                if len(evidence) != 1:
                    raise ValueError('Missing/duplicate module hook evidence')
                result.update(json.loads(evidence[0]))
                recovery = re.findall(r'^(?:# )+REVIEWED_PM_RECOVERY (.+)$', run.stdout, re.MULTILINE)
                if len(recovery) != 1:
                    raise ValueError('Missing/duplicate profile recovery evidence')
                result['profileRecovery'] = json.loads(recovery[0])
                result['failedTests'] = re.findall(r'^not ok \d+ - (.+)$', run.stdout, re.MULTILINE)
            except ValueError as error:
                result['error'] = str(error)
        return result
    except subprocess.TimeoutExpired:
        return {'argv': argv, 'exitCode': None, 'error': 'test timeout'}


def validate(prefix,node,work,timeout):
    chain=load(HERE/'list-patch-drift.py');rt=chain.load_rtbuild(REPO)
    ports=chain.load_ports(HERE/'port-map.txt',REPO)
    for original,name in CASES.items():
        candidate=(HERE/name).resolve(strict=True)
        if original in ports and ports[original]!=candidate: raise ValueError('Port map disagrees with PM manifest')
        ports[original]=candidate
    pins=json.loads((REPO/'runtime/patches/pins.json').read_text(encoding='utf-8'))
    order,_=rt.select_dsh_patches(pins,str(REPO/'runtime/patches'),'ohos')
    last=max(order.index(name) for name in CASES)
    stop=order[last+1] if last+1<len(order) else None
    overlay={};rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=stop,overlay_out=overlay)
    selected=[row for row in rows if row['patch'] in CASES]
    if len(selected)!=4 or any(row['status']!='applies' for row in selected): raise ValueError('Complete PM batch did not apply')
    manifest={};all_targets=set()
    for original in CASES:
        parsed=rt.parse_unified_diff(ports[original].read_text(encoding='utf-8'))
        paths=[rel for rel,hs in parsed]
        if len(paths)!=len(set(paths)) or any(not hs for _,hs in parsed):raise ValueError('Empty/repeated PM target')
        all_targets.update(paths);manifest[original]={'candidateSha256':sha(ports[original]),'targets':paths,'hunks':[len(hs) for _,hs in parsed]}
    if all_targets!=TARGETS:raise ValueError('PM04–07 must preserve manager, boot, CLI boot and public operations files')
    syntax={rel:execute(node,overlay[rel],work,timeout,syntax=True) for rel in TARGETS}
    arms={'fixed':execute(node,script_for(prefix,overlay,work),work,timeout)}
    for arm in ['wrong-root','missing-reconcile']:
        negative=dict(overlay);negative[MANAGER]=negative_source(overlay[MANAGER],arm)
        arms[arm]=execute(node,script_for(prefix,negative,work),work,timeout)
    public = execute(node, operations_script(prefix, overlay[OPERATIONS], work), work, timeout, operations=True)
    return {'manifest':manifest,'predecessors':rows,'syntax':syntax,'arms':arms,'publicOperations':public,
      'overlaySha256':{r:hashlib.sha256(s.encode()).hexdigest() for r,s in overlay.items()},
      'instrumentation':{'target':BOOT,'appendExport':'linkedProfileRoots','scope':'visibility only; original resolver unchanged'},
      'controlledBoundaries':['HMR runExclusive lock boundary','recording OH package backend, no real package download','generation-only target node:fs imports; canonical work paths, no junction'],
      'scope':'finite install transaction seam/profile recovery/owned-generation resolver/live service rollback; not real package download or disk journal proof',
      'passed':all(x['exitCode']==0 for x in syntax.values()) and accepted(arms['fixed']) and all(accepted(arms[a],True) for a in ['wrong-root','missing-reconcile']) and accepted_operations(public, overlay[OPERATIONS])}


def absolute(value):
    result = Path(value)
    if not result.is_absolute():
        raise argparse.ArgumentTypeError('Absolute path required')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('prefix', 'node', 'report', 'work-dir'):
        parser.add_argument('--' + name, type=absolute, required=True)
    parser.add_argument('--timeout', type=float, default=60)
    args = parser.parse_args(argv)
    prefix, node = args.prefix.resolve(strict=True), args.node.resolve(strict=True)
    report, work = args.report.resolve(), args.work_dir.resolve()
    if args.timeout <= 0 or report.is_relative_to(prefix) or work.is_relative_to(prefix):
        parser.error('Positive timeout and outputs outside prefix required')
    document = {'schema': 1, 'scope': 'Finite desktop real PM boot/transaction/live rollback with controlled package and generation IO; no native/backend disk journal/device proof',
                'prefix': str(prefix), 'repo': str(REPO), 'passed': False}
    before_hash, before = fingerprint(prefix)
    document['prefixBeforeSha256'] = before_hash
    input_before = None
    try:
        input_before = inputs(node)
        document['inputsBeforeSha256'] = input_before
        version = json.loads((prefix / 'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']
        if version != '0.2.3-alpha.2':
            raise ValueError('Requires 0.2.3-alpha.2 prefix')
        work.mkdir(parents=True, exist_ok=True)
        document['validation'] = validate(prefix, node, work, args.timeout)
    except (Exception, SystemExit) as error:
        document['error'] = str(error)
    finally:
        after_hash, after = fingerprint(prefix)
        document['prefixAfterSha256'] = after_hash
        document['prefixUnchanged'] = before == after
        document['changedPaths'] = [p for p in sorted(before.keys() | after.keys()) if before.get(p) != after.get(p)]
        try:
            input_after = inputs(node)
            document['inputsAfterSha256'] = input_after
            document['inputsUnchanged'] = input_before is not None and input_before == input_after
        except (Exception, SystemExit) as error:
            document['inputsUnchanged'] = False
            document['inputHashError'] = str(error)
    document['passed'] = (not document.get('error') and document['prefixUnchanged'] and document['inputsUnchanged']
                          and document.get('validation', {}).get('passed', False))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(document, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'passed': document['passed'], 'prefixUnchanged': document['prefixUnchanged'], 'report': str(report)}))
    return 0 if document['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
