#!/usr/bin/env python3
"""Provider headers finite original-12 acceptance plus readonly generation identity.

No generation/build runs here. Generation evidence is checked against actual
source/tool/output files and frozen reviewed hashes, not interpreted as a fresh
rebuild. Browser consumes explicit in-memory staged text, never pristine disk.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[3]
ORIGINAL='provider-discovery-headers.diff'
BASENAME='provider-discovery-headers-alpha2-candidate-v3.diff'
CANDIDATE_SHA='71198d9129b97a9ec12f41eacbf260cbc2bc50ec87b67895c07710676f5ca74b'
FIXTURE=HERE/'reviewed-provider-discovery.test.mjs'
BROWSER='node_modules/@deepseek-ai/dsh-api-remotes/lib/client.js'
GENERATED={
 'typert.host.js':'a2f87ca58c2615c50b38cf25bd27304dd16b6d1a94399b87c34dc489a4499ce0',
 'typert.host.d.ts':'5e2d26ee86d0fe170dac8cd3f5854e67bdea334c57f40a5766ace57b8304c17d',
 'typert.remote-client.js':'e20adf718060134223d1b1438ced1c34a6c9cdd6dc48a8e7a2bc2536eb70bcce',
 'typert.remote-client.d.ts':'2d1f5fa5fa358957f4315a2889984a83dc624d5d2e582464aa469f53b50bee42',
}
PATCHED_TS={
 'packages/llm/llm/src/index.ts':'7f9a6880c9a80d97baa3317a0f84eecb20feefb5eabb23b425b86e1138a5b996',
 'packages/llm/llm/src/types.ts':'15edaa4272ca07e866fc4228a5b757e742cda5c554b22ce29f92a133520773a9',
 'packages/llm/llm-pi-ai/src/discovery.ts':'806b7139a98cac249d447265ac8875b4545a222c1b08a6fbab11a91b5d8db892',
}
TOOLS={'@deepseek-ai/dsh-typert-generator':'0.2.3-alpha.2','typescript':'6.0.3','tsdown':'0.22.2','rolldown':'1.1.1','lightningcss':'1.33.0'}
BASE_FAILURES={
 'Host and remote client normal and strict codecs carry draft headers',
 'header-aware Remote capability delegates through the same real HTTP adapter',
 'bundled browser Remote assembly retains the typed headers and tool schema',
 'new draft reaches a real gateway that requires its request header',
 'explicit draft headers replace stored keys and an empty list clears them for this request',
 'openai-completions retains controlled auth, version and attribution precedence',
 'openai-responses retains controlled auth, version and attribution precedence',
 'anthropic-messages retains controlled auth, version and attribution precedence',
 'malformed draft header fails before network and does not echo its value',
}


def sha(raw):return hashlib.sha256(raw).hexdigest()
def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def targets():
 return {'node_modules/@deepseek-ai/'+r for r in ('dsh-llm/lib/index.js','dsh-llm/lib/typert.host.js','dsh-llm/lib/typert.remote-client.js','dsh-llm/lib/typert.remote-client.d.ts','dsh-llm/lib/types/index.js','dsh-llm/lib/types/index.d.ts','dsh-llm/lib/types/types.d.ts','dsh-llm-pi-ai/lib/index.js','dsh-api-remotes/lib/client.js')}


def stage(chain,rt,prefix,ports):
 baseline={};rows=chain.walk(rt,REPO,prefix,'ohos',ports=ports,strict_ports=True,stop_before=ORIGINAL,overlay_out=baseline)
 parsed=rt.parse_unified_diff((HERE/BASENAME).read_text(encoding='utf-8'))
 if len(parsed)!=9 or {r for r,_ in parsed}!=targets() or any(not h for _,h in parsed):raise ValueError('Expected all nine provider targets')
 fixed=dict(baseline)
 for r,h in parsed:
  if r not in baseline:baseline[r]=(prefix/r).read_text(encoding='utf-8',errors='surrogateescape')
  fixed[r]=rt.apply_hunks(baseline[r],h,BASENAME)
 return {'baseline':baseline,'fixed':fixed},rows


def declaration_identity(prefix,fixed):
 llm='node_modules/@deepseek-ai/dsh-llm/lib/'
 for file,digest in GENERATED.items():
  raw=fixed.get(llm+file)
  if raw is None:raw=(prefix/(llm+file)).read_text(encoding='utf-8')
  if sha(raw.encode())!=digest:raise ValueError('Generated identity mismatch: '+file)
 remote=fixed[llm+'typert.remote-client.d.ts']
 if remote.count('discoverModelsWithHeaders')!=3 or 'request: LlmModelDiscoveryRequest' not in remote:raise ValueError('Remote declaration capability/schema mismatch')
 if 'headers?:' not in fixed[llm+'types/types.d.ts'] or 'name: string' not in fixed[llm+'types/types.d.ts'] or 'value: string' not in fixed[llm+'types/types.d.ts']:raise ValueError('Request declaration header shape mismatch')
 if sha(fixed[BROWSER].encode())!='5269e909acaf69594df11ba20e5c29f05bb818931aaa483a7fb6b44fec96fc7a':raise ValueError('Generated browser identity mismatch')
 return {'generatedSha256':GENERATED,'remoteDeclarationMethods':3,'hostDeclarationUnchanged':True,'runtimeDeclarationExecutionClaim':False}


def generation_identity(work,source,tools):
 ev=json.loads((work/'GEN-EVIDENCE.json').read_text(encoding='utf-8'))
 log=(work/'generation-real-stdout.txt').read_text(encoding='utf-8')
 if 'generation_stdout' in ev or ev.get('generation_stdout_real')!=log or ev.get('generation_exit')!=0:raise ValueError('Actual generation stdout identity missing')
 if sha((work/'alpha2-src.tar.gz').read_bytes())!='502aef27d684159e33a7c8c75a7815942a26ab64f375d0d164e6a28a01c2496f':raise ValueError('Source archive mismatch')
 for r,d in PATCHED_TS.items():
  if sha((source/r).read_bytes())!=d:raise ValueError('Full patched source mismatch: '+r)
 for script in ('gen-host-remote.mjs','gen-browser.mjs'):
  text=(work/script).read_text(encoding='utf-8')
  if 'slice(0, 16)' in text or any(d not in text for d in PATCHED_TS.values()):raise ValueError('Full source identity guard absent: '+script)
 versions={}
 for name,version in TOOLS.items():
  versions[name]=json.loads((tools/'node_modules'/name/'package.json').read_text(encoding='utf-8'))['version']
  if versions[name]!=version:raise ValueError('Tool version mismatch: '+name)
  browser_manifest=source.parent/'node_modules'/name/'package.json'
  if json.loads(browser_manifest.read_text(encoding='utf-8'))['version']!=version:raise ValueError('Source-resolved browser tool version mismatch: '+name)
 browser_artifact=work/'alpha2-candidates/pd-browser-gen-out/remotes-client.js'
 if sha(browser_artifact.read_bytes())!='5269e909acaf69594df11ba20e5c29f05bb818931aaa483a7fb6b44fec96fc7a':raise ValueError('Actual generated browser artifact mismatch')
 if sha((tools/'package-lock.json').read_bytes())!='d5dae6417c25b9a6bb58c6fed2979f7932f77998d58141b306e5395a6c376771':raise ValueError('Tool lock mismatch')
 for f,d in GENERATED.items():
  if sha((work/'alpha2-candidates/gen-host-remote-out'/f).read_bytes())!=d:raise ValueError('Generated artifact mismatch: '+f)
 manifest=json.loads((work/'alpha2-candidates/candidate-manifest-v2.json').read_text(encoding='utf-8'))
 if len(manifest)!=9 or {r['path'] for r in manifest}!=targets():raise ValueError('Generation manifest must have all nine targets')
 return {'mode':'readonly frozen-generation/source/tool identity, not regeneration','versions':versions,'sourceSha256':PATCHED_TS,'actualCapturedStdout':log,'generatorVersionReason':'alpha.2 source needs matching alpha.2 Typert analyzer; rc.1 tool contract belongs to previous source','generationNode':ev.get('node')}


def snapshot(node,work,source,tools):
 paths={Path(__file__).resolve(),node,FIXTURE,HERE/BASENAME,HERE/'list-patch-drift.py',HERE/'validate-reviewed-terminal.py',HERE/'validate-reviewed-tools-protocol.py',REPO/'runtime/lib/rtbuild.py',HERE/'port-map.txt',REPO/'runtime/patches/pins.json',REPO/'runtime/patches/series',REPO/'runtime/tests/provider-discovery-headers.test.mjs',work/'GEN-EVIDENCE.json',work/'generation-real-stdout.txt',work/'gen-host-remote.mjs',work/'gen-browser.mjs',work/'alpha2-src.tar.gz',work/'alpha2-candidates/candidate-manifest-v2.json',tools/'package-lock.json',tools/'package.json'}
 paths.update(source/r for r in PATCHED_TS);paths.update(tools/'node_modules'/n/'package.json' for n in TOOLS)
 for tool_root in (tools/'node_modules',source.parent/'node_modules'):
  for name in TOOLS:
   package=tool_root/name
   paths.update(p for p in package.rglob('*') if p.is_file())
 # The workspace generator's type graph and browser preset are source inputs,
 # not just the three edited TypeScript files.
 paths.update(p for p in source.rglob('*.ts') if 'node_modules' not in p.parts)
 paths.update(p for p in source.rglob('package.json') if 'node_modules' not in p.parts)
 paths.update(p for p in source.rglob('tsconfig*.json') if 'node_modules' not in p.parts)
 paths.update((work/'alpha2-candidates/gen-host-remote-out').glob('*'));paths.add(work/'alpha2-candidates/pd-browser-gen-out/remotes-client.js')
 paths.update((REPO/'runtime/patches').rglob('*.diff'));paths.update(HERE.rglob('*.diff'))
 files={str(p.resolve()):sha(p.read_bytes()) for p in sorted(paths) if p.is_file()}
 return {'files':files,'sha256':sha(json.dumps(files,sort_keys=True).encode())}


def script_for(prefix,overlay):
 modules={unquote((prefix/r).as_uri()).casefold():{'source':s,'format':'commonjs' if r.endswith('.cjs') else 'module'} for r,s in overlay.items() if r.endswith(('.js','.mjs','.cjs'))}
 return ("import {registerHooks} from 'node:module';\nconst modules="+json.dumps(modules,ensure_ascii=True)+';const moduleHookCounts={};\n'
 +"registerHooks({load(url,ctx,next){const key=decodeURIComponent(url).toLowerCase();if(Object.hasOwn(modules,key)){moduleHookCounts[key]=(moduleHookCounts[key]||0)+1;return {...modules[key],shortCircuit:true};}return next(url,ctx);}});\n"
 +"process.on('exit',()=>console.log('# REVIEWED_PROVIDER_HOOK '+JSON.stringify(moduleHookCounts)));\n"
 +'globalThis.__REVIEWED_PROVIDER_BROWSER__='+json.dumps(overlay[BROWSER],ensure_ascii=True)+';\n'
 +'await import('+json.dumps(FIXTURE.as_uri())+');\n')


def accepted(run,arm):
 names=set() if arm=='fixed' else BASE_FAILURES
 failures=run.get('failures',{})
 return (not run.get('error') and run.get('exitCode')==(0 if arm=='fixed' else 1) and run.get('counts')=={'tests':12,'pass':12-len(names),'fail':len(names),'skipped':0,'cancelled':0,'todo':0}
  and set(failures)==names and run.get('hooksPassed') is True and run.get('browserSourcePassed') is True
  and all(r.get('code') in ('ERR_ASSERTION','ERR_TEST_FAILURE','llm/model-discovery-rejected') and 'Cannot find module' not in r.get('diagnostic','') for r in failures.values()))


def execute(common,protocol,node,prefix,work,overlay,arm,timeout):
 temp=(work/arm).resolve()
 if temp.is_relative_to(prefix):raise ValueError('Work resolves inside prefix')
 temp.mkdir(parents=True,exist_ok=True)
 required=['node_modules/@deepseek-ai/'+r for r in ('dsh-llm/lib/index.js','dsh-llm/lib/typert.host.js','dsh-llm/lib/typert.remote-client.js','dsh-llm-pi-ai/lib/index.js')]
 complete=dict(overlay)
 for r in required:
  if r not in complete:complete[r]=(prefix/r).read_text(encoding='utf-8')
 args=[str(node),'--test-reporter=tap','--input-type=module','-']
 try:
  p=subprocess.run(args,input=script_for(prefix,complete),capture_output=True,encoding='utf-8',errors='replace',env=common.clean_environment(prefix,temp),cwd=temp,timeout=timeout)
  run={'argv':args,'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  try:
   run['counts']=common.tap_counts(p.stdout);run['failures']=protocol.failures(p.stdout)
   hooks=re.findall(r'^# REVIEWED_PROVIDER_HOOK (.+)$',p.stdout,re.M)
   if len(hooks)!=1:raise ValueError('Missing/duplicate hooks')
   hits=json.loads(hooks[0]);run['hookCounts']=hits;run['hooksPassed']=all(hits.get(unquote((prefix/r).as_uri()).casefold())==1 for r in required)
   hashes=re.findall(r'^# PROVIDER_BROWSER_SHA256 ([0-9a-f]{64})$',p.stdout,re.M)
   run['browserSourceSha256']=hashes;run['browserSourcePassed']=hashes==[sha(complete[BROWSER].encode())]
  except (ValueError,KeyError) as error:run['error']=str(error)
 except subprocess.TimeoutExpired:run={'exitCode':None,'error':'outer timeout is not baseline evidence'}
 run['overlaySha256']={r:sha(s.encode('utf-8',errors='surrogateescape')) for r,s in sorted(complete.items())};run['passed']=accepted(run,arm);return run


def absolute(value):
 p=Path(value)
 if not p.is_absolute():raise argparse.ArgumentTypeError('Absolute path required')
 return p


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 for n in ('prefix','node','report','work-dir','generation-work','generation-source','generation-tools'):parser.add_argument('--'+n,type=absolute,required=True)
 parser.add_argument('--timeout',type=float,default=90);a=parser.parse_args(argv)
 prefix,node=a.prefix.resolve(strict=True),a.node.resolve(strict=True);report,work=a.report.resolve(),a.work_dir.resolve();gw,gs,gt=a.generation_work.resolve(strict=True),a.generation_source.resolve(strict=True),a.generation_tools.resolve(strict=True)
 if a.timeout<=0 or report.is_relative_to(prefix) or work.is_relative_to(prefix):parser.error('Positive timeout and external report/work required')
 before_inputs=snapshot(node,gw,gs,gt);common=load(HERE/'validate-reviewed-terminal.py','provider_common');protocol=load(HERE/'validate-reviewed-tools-protocol.py','provider_protocol');before_hash,before=common.fingerprint(prefix)
 doc={'schema':1,'scope':'Original twelve codec/header/auth/loopback cases plus readonly frozen generator/declaration identity; no regeneration, caller cancellation or device claim','prefix':str(prefix),'node':str(node),'prefixBeforeSha256':before_hash,'passed':False}
 try:
  version=subprocess.run([str(node),'--version'],capture_output=True,encoding='utf-8',env=common.clean_environment(prefix,work),timeout=10)
  doc['actualNodeVersion']=version.stdout.strip()
  if version.returncode!=0 or not re.fullmatch(r'v(?:24|26)\.\d+\.\d+',doc['actualNodeVersion']):raise ValueError('Supported Node majors 24/26 with actual version evidence required')
  if json.loads((prefix/'node_modules/@deepseek-ai/dsh/package.json').read_text(encoding='utf-8'))['version']!='0.2.3-alpha.2':raise ValueError('Requires alpha.2')
  if sha((HERE/BASENAME).read_bytes())!=CANDIDATE_SHA:raise ValueError('Frozen v3 candidate changed')
  doc['generationIdentity']=generation_identity(gw,gs,gt)
  chain=load(HERE/'list-patch-drift.py','provider_chain');rt=chain.load_rtbuild(REPO);ports=chain.load_ports(HERE/'port-map.txt',REPO)
  if ORIGINAL in ports and ports[ORIGINAL].resolve()!=(HERE/BASENAME).resolve():raise ValueError('Map disagrees')
  arms,rows=stage(chain,rt,prefix,ports);doc['declarationIdentity']=declaration_identity(prefix,arms['fixed']);work.mkdir(parents=True,exist_ok=True)
  runs={arm:execute(common,protocol,node,prefix,work,ov,arm,a.timeout) for arm,ov in arms.items()};doc['validation']={'predecessors':rows,'arms':runs,'passed':all(r['passed'] for r in runs.values())}
 except (Exception,SystemExit) as error:doc['error']=str(error)
 finally:
  after_hash,after=common.fingerprint(prefix);doc['prefixAfterSha256']=after_hash;doc['prefixUnchanged']=before==after;doc['changedPaths']=[p for p in sorted(before.keys()|after.keys()) if before.get(p)!=after.get(p)]
  try:
   after_inputs=snapshot(node,gw,gs,gt);doc.update(inputsBefore=before_inputs,inputsAfter=after_inputs,inputsUnchanged=before_inputs==after_inputs,changedInputs=[p for p in sorted(before_inputs['files'].keys()|after_inputs['files'].keys()) if before_inputs['files'].get(p)!=after_inputs['files'].get(p)])
  except Exception as error:doc.update(inputsBefore=before_inputs,inputsUnchanged=False,inputError=str(error))
 doc['passed']=not doc.get('error') and doc['prefixUnchanged'] and doc.get('inputsUnchanged',False) and doc.get('validation',{}).get('passed',False)
 report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(doc,indent=2,ensure_ascii=True)+'\n',encoding='utf-8');print(json.dumps({'passed':doc['passed'],'prefixUnchanged':doc['prefixUnchanged'],'inputsUnchanged':doc.get('inputsUnchanged',False),'report':str(report)}));return 0 if doc['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
