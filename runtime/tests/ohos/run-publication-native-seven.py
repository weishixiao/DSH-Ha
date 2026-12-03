#!/usr/bin/env python3
"""PRIVATE Linux experiment: same-source pre-Start publication binding + original integration7.
Only private staged node pin changes. Not a production runtime builder or device proof.
"""
import argparse,hashlib,importlib.util,io,json,os,platform,re,shutil,subprocess,sys,tarfile,urllib.request
from pathlib import Path
from urllib.parse import unquote
sys.dont_write_bytecode=True
NODE_VERSION='24.22.3'
NODE_ARCHIVE_SHA='4f2b175a6d53a5c617a80dba2676238a0688cef28c6da4eba35c7d844e66fcfb'
NODE_URL='https://nodejs.org/dist/v24.22.3/node-v24.22.3-linux-x64.tar.xz'
CANDIDATES={
 'zzzzzzz-ohos-session-publication.diff':('zzzzzzz-ohos-session-publication-alpha2.diff','6b83cbbc61090c0be79f791172b302f000b0b3b43d2835b0d99ee6d913b7b0c9'),
 'zzzzzzzz-ohos-atomic-publication.diff':('zzzzzzzz-ohos-atomic-publication-alpha2.diff','79de97d17623157efc7296d1049d682682b1bec9104e6350a7ff372a8e7902fb')}
SESSION='node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/index.js'
ATTACHMENT='node_modules/@deepseek-ai/dsh-attachment-local/lib/index.js'


def sha(p):
 d=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):d.update(b)
 return d.hexdigest()


def tree(root):
 return{p.relative_to(root).as_posix():sha(p)for p in sorted(root.rglob('*'))if p.is_file()and'__pycache__'not in p.parts}


def digest_inventory(rows):return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()


def safe_layout(repo,node_root,work,report):
 for p in[repo,node_root,work,report]:
  if not p.is_absolute():raise ValueError('Absolute paths required')
 if work.exists()or work.is_symlink():raise ValueError('Use a new private work directory')
 for source in[repo.resolve(),node_root.resolve()]:
  if work.resolve().is_relative_to(source)or source.is_relative_to(work.resolve())or report.resolve().is_relative_to(source):raise ValueError('Output overlaps immutable source/toolchain')
 if report.resolve().is_relative_to(work.resolve()):raise ValueError('Keep report outside work for failed-work inspection')


def verify_node_archive(data,node_root):
 if hashlib.sha256(data).hexdigest()!=NODE_ARCHIVE_SHA:raise ValueError('Official Node runtime archive SHA differs')
 proof={}
 with tarfile.open(fileobj=io.BytesIO(data),mode='r:xz')as tar:
  for member in tar:
   name=member.name;prefix='node-v'+NODE_VERSION+'-linux-x64/'
   if not member.isfile()or not name.startswith(prefix):continue
   rel=name[len(prefix):]
   if rel=='bin/node'or rel.startswith('include/node/'):
    expected=tar.extractfile(member).read();path=node_root/rel
    if not path.is_file()or path.is_symlink()or path.read_bytes()!=expected:raise ValueError('Node executable/header differs from verified archive: '+rel)
    proof[rel]=hashlib.sha256(expected).hexdigest()
 if 'bin/node'not in proof or'include/node/node.h'not in proof or'include/node/node_api.h'not in proof or'include/node/node_version.h'not in proof:raise ValueError('Archive missing required Node headers')
 header=(node_root/'include/node/node_version.h').read_text()
 for macro,value in[('MAJOR','24'),('MINOR','22'),('PATCH','3')]:
  if not re.search(r'#define\s+NODE_'+macro+r'_VERSION\s+'+value+r'\b',header):raise ValueError('Node header version mismatch')
 return{'archiveUrl':NODE_URL,'archiveSha256':NODE_ARCHIVE_SHA,'memberHashes':proof}


def stage_source(repo,stage):
 # Only runtime sources are needed. Never copy installed node_modules or mutable prefixes.
 shutil.copytree(repo/'runtime',stage/'runtime',ignore=shutil.ignore_patterns('node_modules','out','__pycache__'))
 before=tree(stage);pin=stage/'runtime/ohos/node-version.json';old=pin.read_bytes()
 if json.loads(old)!='24.22.1':raise ValueError('Reviewed original Node pin changed')
 pin.write_bytes(b'"24.22.3"\n');after=tree(stage)
 changed=[r for r in sorted(before.keys()|after.keys())if before.get(r)!=after.get(r)]
 if changed!=['runtime/ohos/node-version.json']:raise ValueError('Unexpected source staging edits')
 return{'before':before,'after':after,'allowedChanges':changed,'pinBeforeSha256':hashlib.sha256(old).hexdigest(),'pinAfterSha256':sha(pin),'fixtureOverride':'private migration experiment only; official pin unchanged'}


def clean_env(node_root,work):
 return{'PATH':str(node_root/'bin')+':/usr/bin:/bin','HOME':str(work/'npm-home'),'LANG':'C.UTF-8','LC_ALL':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1','NPM_CONFIG_USERCONFIG':'/dev/null','NPM_CONFIG_GLOBALCONFIG':str(work/'empty-global.npmrc'),'NPM_CONFIG_REGISTRY':'https://registry.npmjs.org'}


def exact_counts(output):
 out={}
 for key in['tests','pass','fail','cancelled','skipped','todo']:
  matches=re.findall(r'^# '+key+r' (\d+)\s*$',output,re.M)
  if len(matches)!=1:raise ValueError('Missing/duplicate TAP count '+key)
  out[key]=int(matches[0])
 return out


MISSING_BINDING_SCRIPT="try{process._linkedBinding('dsh_ohos_publication')}catch(error){console.log(JSON.stringify({name:error.name,code:error.code,message:error.message,version:process.version}));process.exitCode=1;}"


def missing_binding_pass(row):
 if row.get('exitCode')!=1:return False
 try:record=json.loads(row.get('stdout',''))
 except(ValueError,TypeError):return False
 return record=={'name':'Error','code':'ERR_INVALID_MODULE','message':'No such binding was linked: dsh_ohos_publication','version':'v'+NODE_VERSION}


def exact_hooks(output):
 records=re.findall(r'^# (?:\\# )?PUBLICATION_NATIVE_HOOK (.+)$',output,re.M)
 if len(records)!=1:return{}
 try:hooks=json.loads(records[0])
 except ValueError:return{}
 return hooks if hooks=={'attachment':1,'session':1}and all(type(value)is int for value in hooks.values())else{}


def native_pass(row):return row.get('exitCode')==0 and row.get('counts')=={'tests':7,'pass':7,'fail':0,'cancelled':0,'skipped':0,'todo':0}and row.get('hooks')=={'attachment':1,'session':1}


def memory_loader(stage,prefix,overlay):
 # Do not modify original load-internals or write beside npm prefix. It requests
 # actual modules via a test-only exporter; the original whole module still runs.
 helper=unquote((stage/'runtime/tests/ohos/load-internals.mjs').as_uri());entry=(stage/'runtime/tests/ohos/publication-integration.test.mjs').as_uri()
 companion=(prefix/'node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/dsh-go-deletion.mjs').as_uri()
 modules={}
 for rel,source in overlay.items():
  if not rel.endswith(('.js','.mjs','.cjs')):continue
  parent=(prefix/rel).parent;fmt='commonjs'if rel.endswith('.cjs')else'module'
  if rel.endswith('.js'):
   while parent!=prefix and not(parent/'package.json').exists():parent=parent.parent
   if(parent/'package.json').exists()and json.loads((parent/'package.json').read_text()).get('type')!='module':fmt='commonjs'
  modules[unquote((prefix/rel).as_uri())]={'format':fmt,'source':source}
 modules[unquote(companion)]={'format':'module','source':(stage/'runtime/session-deletion/core.mjs').read_text()}
 return("import{registerHooks,createRequire}from'node:module';import{readFileSync}from'node:fs';import{pathToFileURL}from'node:url';"
 +'const modules='+json.dumps(modules)+';const helper='+json.dumps(helper)+';const companion='+json.dumps(companion)+';const additions=new Map();const hits={attachment:0,session:0};const require=createRequire('+json.dumps(str(prefix/'package.json'))+');'
 +"globalThis[Symbol.for('reviewed.native.loadInternals')]=async(name,names)=>{const url=pathToFileURL(require.resolve(name)).href;const key=decodeURIComponent(url);let source=modules[key]?.source??readFileSync(new URL(url),'utf8');const exports=new Set();for(const match of source.matchAll(/export\\s*\\{([^}]+)\\}/g))for(const part of match[1].split(',')){const bits=part.trim().split(/\\s+as\\s+/);exports.add(bits.at(-1));}const missing=names.filter(n=>!exports.has(n));additions.set(key,missing);return import(url);};"
 +"registerHooks({resolve(s,c,next){if(s.endsWith('/dsh-go-deletion.mjs'))return{url:companion,shortCircuit:true};return next(s,c)},load(url,c,next){const key=decodeURIComponent(url);if(key===helper)return{format:'module',shortCircuit:true,source:\"export const loadInternals=(name,names)=>globalThis[Symbol.for('reviewed.native.loadInternals')](name,names);\"};let record=modules[key];if(!record)return next(url,c);let source=record.source;if(additions.has(key)){const names=additions.get(key);if(names.length)source+='\\nexport { '+names.join(', ')+' };\\n';}if(url.endsWith('/dsh-attachment-local/lib/index.js'))hits.attachment++;if(url.endsWith('/dsh-session-persistence-jsonl/lib/index.js'))hits.session++;return{...record,source,shortCircuit:true};}});"
 +"process.on('exit',()=>{console.log('# PUBLICATION_NATIVE_HOOK '+JSON.stringify(hits));if(hits.attachment!==1||hits.session!==1)process.exitCode=1;});")


def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__)
 for key in['repo','node-root','work','report']:parser.add_argument('--'+key,type=Path,required=True)
 parser.add_argument('--node-archive',type=Path,help='Optional cached exact official archive; otherwise HTTPS fetch')
 args=parser.parse_args(argv);repo,node_root=args.repo.resolve(strict=True),args.node_root.resolve(strict=True);work,report=args.work.absolute(),args.report.absolute();safe_layout(repo,node_root,work,report)
 document={'schema':1,'passed':False,'scope':'Linux real same-source C++ pre-Start linked fixture + seven original integration cases; not HAP/device proof','commands':[]}
 source_before=tree(repo/'runtime');node_before=tree(node_root/'include/node');work.mkdir(parents=True);(work/'empty-global.npmrc').write_bytes(b'');env=clean_env(node_root,work)
 def run(label,command,*,extra=None,timeout=60,check=True):
  try:
   p=subprocess.run(list(map(str,command)),cwd=work,env={**env,**(extra or{})},capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout);row={'label':label,'argv':list(map(str,command)),'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
  except subprocess.TimeoutExpired:row={'label':label,'argv':list(map(str,command)),'exitCode':None,'error':'timeout'}
  document['commands'].append(row);(work/(label+'.json')).write_text(json.dumps(row,indent=2)+'\n');(work/(label+'.log')).write_text(row.get('stdout','')+row.get('stderr',''))
  if check and row['exitCode']!=0:raise ValueError(label+' failed')
  return row
 try:
  if platform.system()!='Linux'or platform.machine()not in['x86_64','amd64']:raise ValueError('Real Linux x64 execution required')
  data=args.node_archive.read_bytes()if args.node_archive else urllib.request.build_opener(urllib.request.ProxyHandler({})).open(NODE_URL,timeout=60).read()
  document['toolchain']=verify_node_archive(data,node_root);node=node_root/'bin/node'
  if run('node-version',[node,'--version'])['stdout'].strip()!='v'+NODE_VERSION:raise ValueError('Actual Node version differs')
  run('compiler-version',['c++','--version']);stage=work/'source';document['sourceStage']=stage_source(repo,stage)
  native=work/'native';run('build-native',['bash',stage/'runtime/tests/ohos/build-publication-native.sh',node_root,native],timeout=120)
  header=native/'dsh_node_version.h'
  if '#define DSH_NODE_VERSION_STRING "24.22.3"'not in header.read_text():raise ValueError('Generated native header version differs')
  document['nativeIdentity']={str(p):sha(p)for p in[native/'publication.node',native/'libpublication-test-linked.so',header,stage/'runtime/ohos/host/publication_binding.cc',stage/'runtime/tests/ohos/build-publication-native.sh']}
  smoke="const assert=require('node:assert/strict');const{Worker}=require('node:worker_threads');const b=process._linkedBinding('dsh_ohos_publication');for(const n of ['renameNoReplace','lockExclusive','setOwnershipMarker','getOwnershipMarker','getSystemBuildIdentity'])assert.equal(typeof b[n],'function');const w=new Worker('const{parentPort}=require(\"node:worker_threads\");parentPort.postMessage(typeof process._linkedBinding(\"dsh_ohos_publication\").renameNoReplace)',{eval:true});w.once('message',v=>{assert.equal(v,'function');console.log('REAL_LINKED_MAIN_WORKER_OK')});w.once('error',e=>{throw e});"
  linked=str(native/'libpublication-test-linked.so');run('linked-smoke',[node,'--jitless','-e',smoke],extra={'LD_PRELOAD':linked});missing=run('missing-binding-control',[node,'-e',MISSING_BINDING_SCRIPT],check=False)
  if not missing_binding_pass(missing):raise ValueError('Missing-preload control did not report exact missing linked binding')
  prefix=work/'prefix';prefix.mkdir();lockdir=stage/'runtime/locks/dsh-0.2.3-alpha.2'
  for name in['package.json','package-lock.json']:shutil.copyfile(lockdir/name,prefix/name)
  run('npm-ci',[node,node_root/'lib/node_modules/npm/bin/npm-cli.js','ci','--prefix',prefix,'--ignore-scripts','--include=optional','--no-audit','--no-fund','--userconfig','/dev/null','--cache',work/'npm-cache'],timeout=300)
  prefix_before=tree(prefix);pa=stage/'runtime/sources/deepseek-harness/patches-alpha2';spec=importlib.util.spec_from_file_location('native_chain',pa/'list-patch-drift.py');chain=importlib.util.module_from_spec(spec);spec.loader.exec_module(chain);rt=chain.load_rtbuild(stage);ports=chain.load_ports(pa/'port-map.txt',stage)
  for original,(name,expected)in CANDIDATES.items():
   candidate=pa/name
   if not candidate.is_file()or sha(candidate)!=expected:raise ValueError('Frozen publication candidate missing/changed: '+name)
   ports[original]=candidate
  overlay={};rows=chain.walk(rt,stage,prefix,'ohos',ports=ports,strict_ports=True,stop_before='zzzzzzzz-ohos-atomic-publication.diff',overlay_out=overlay)
  atomic=pa/CANDIDATES['zzzzzzzz-ohos-atomic-publication.diff'][0];parsed=rt.parse_unified_diff(atomic.read_text())
  if set(rel for rel,_ in parsed)!={SESSION,ATTACHMENT}or len(parsed)!=2:raise ValueError('Atomic targets incomplete')
  for rel,hs in parsed:overlay[rel]=rt.apply_hunks(overlay.get(rel)or(prefix/rel).read_text(),hs,atomic.name)
  document['patches']={'predecessors':rows,'candidateHashes':{n:expected for n,expected in CANDIDATES.values()},'targetHashes':{r:hashlib.sha256(overlay[r].encode()).hexdigest()for r in[SESSION,ATTACHMENT]}}
  loader=work/'integration-memory-loader.mjs';loader.write_text(memory_loader(stage,prefix,overlay));home=work/'home';home.mkdir()
  argv=[node,'--jitless','--import',loader,'--import',stage/'runtime/ohos/sim/preload.mjs','--import',stage/'runtime/ohos/publication/preload.mjs','--test','--test-reporter=tap',stage/'runtime/tests/ohos/publication-integration.test.mjs']
  row=run('integration-seven',argv,extra={'LD_PRELOAD':linked,'DSH_HOME':str(home),'DSH_TEST_PREFIX':str(prefix),'DSH_GO_OHOS_SIM_PLATFORM':'openharmony'},timeout=120,check=False)
  row['counts']=exact_counts(row['stdout']);row['hooks']=exact_hooks(row['stdout']);document['integration']=row
  document['prefixUnchanged']=prefix_before==tree(prefix);document['prefixBeforeSha256']=digest_inventory(prefix_before);document['prefixAfterSha256']=digest_inventory(tree(prefix))
  if not native_pass(row):raise ValueError('Original native integration seven did not pass exactly')
  if not document['prefixUnchanged']:raise ValueError('Npm prefix was modified during tests')
  document['passed']=True
 except(Exception,SystemExit)as error:document['error']=str(error)
 finally:
  document['originalRuntimeUnchanged']=source_before==tree(repo/'runtime');document['nodeHeadersUnchanged']=node_before==tree(node_root/'include/node')
  document['passed']=document['passed']and document['originalRuntimeUnchanged']and document['nodeHeadersUnchanged']
  report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(document,indent=2)+'\n');print(json.dumps({'passed':document['passed'],'report':str(report)}))
 return 0 if document['passed']else 1
if __name__=='__main__':raise SystemExit(main())
