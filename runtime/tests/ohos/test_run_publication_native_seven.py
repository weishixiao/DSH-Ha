#!/usr/bin/env python3
"""Private driver unit tests only: no Linux compile or runtime-prefix execution."""
import hashlib,importlib.util,io,json
from pathlib import Path
import subprocess,sys,tarfile,tempfile,unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
spec=importlib.util.spec_from_file_location('native7',Path(__file__).with_name('run-publication-native-seven.py'));v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
class NativeDriverTests(unittest.TestCase):
 def archive(self,files):
  buffer=io.BytesIO()
  with tarfile.open(fileobj=buffer,mode='w:xz')as tar:
   for rel,data in files.items():
    row=tarfile.TarInfo('node-v24.22.3-linux-x64/'+rel);row.size=len(data);tar.addfile(row,io.BytesIO(data))
  return buffer.getvalue()
 def test_exact_official_members_and_header_macro_consistency(self):
  files={'bin/node':b'fixture-node','include/node/node.h':b'node header','include/node/node_api.h':b'napi header','include/node/node_version.h':b'#define NODE_MAJOR_VERSION 24\n#define NODE_MINOR_VERSION 22\n#define NODE_PATCH_VERSION 3\n'};data=self.archive(files)
  with tempfile.TemporaryDirectory()as root:
   p=Path(root)
   for rel,b in files.items():q=p/rel;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b)
   with patch.object(v,'NODE_ARCHIVE_SHA',hashlib.sha256(data).hexdigest()):
    proof=v.verify_node_archive(data,p);self.assertEqual(len(proof['memberHashes']),4)
    (p/'include/node/node_api.h').write_bytes(b'foreign')
    with self.assertRaises(ValueError):v.verify_node_archive(data,p)
   with self.assertRaises(ValueError):v.verify_node_archive(data,p)
 def test_private_staging_only_changes_version_pin(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);repo=p/'repo';runtime=repo/'runtime/ohos';runtime.mkdir(parents=True);(runtime/'node-version.json').write_bytes(b'"24.22.1"\n');(runtime/'source.cc').write_text('same-source');stage=p/'stage'
   result=v.stage_source(repo,stage);self.assertEqual(result['allowedChanges'],['runtime/ohos/node-version.json']);self.assertEqual((runtime/'node-version.json').read_bytes(),b'"24.22.1"\n');self.assertEqual((stage/'runtime/ohos/source.cc').read_text(),'same-source');self.assertEqual(json.loads((stage/'runtime/ohos/node-version.json').read_text()),'24.22.3')
 def test_seven_zero_skip_real_hook_evidence_required(self):
  good={'exitCode':0,'counts':{'tests':7,'pass':7,'fail':0,'cancelled':0,'skipped':0,'todo':0},'hooks':{'attachment':1,'session':1}}
  self.assertTrue(v.native_pass(good))
  for key in good['counts']:self.assertFalse(v.native_pass({**good,'counts':{**good['counts'],key:good['counts'][key]+1}}))
  self.assertFalse(v.native_pass({**good,'hooks':{}}));self.assertFalse(v.native_pass({**good,'exitCode':1}))
 def test_exact_hooks_accepts_actual_tap_escape_and_direct_record(self):
  # Captured integration stdout in native run 47051326294 (one literal backslash).
  actual='# \\# PUBLICATION_NATIVE_HOOK {"attachment":1,"session":1}'
  direct='# PUBLICATION_NATIVE_HOOK {"attachment":1,"session":1}'
  for line in[actual,direct]:
   self.assertEqual(v.exact_hooks('TAP version 13\n'+line+'\n# tests 7\n'),{'attachment':1,'session':1})
  for output in['',direct+'\n'+direct,actual+'\n'+actual,direct+'\n'+actual,'noise '+actual,actual+' trailing',actual.replace('\\#','#'),actual.replace('\\#','\\\\#'),direct.replace('"attachment":1','"attachment":0'),direct.replace('"session":1','"session":2'),direct.replace('"session":1','"session":true'),direct.replace('"session":1','"other":1'),direct.replace('{','[{').replace('}','}]'),direct.replace('{"attachment":1,"session":1}','null'),direct.replace('{"attachment":1,"session":1}','{bad json}')]:
   with self.subTest(output=output):self.assertEqual(v.exact_hooks(output),{})
 def test_output_new_and_source_separate(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);repo=p/'repo';node=p/'node';repo.mkdir();node.mkdir();v.safe_layout(repo,node,p/'work',p/'report.json')
   for work in[repo/'work',node/'work',p]:
    with self.assertRaises(ValueError):v.safe_layout(repo,node,work,p/'report.json')
 def test_loader_keeps_whole_source_and_intercepts_only_prefix_visibility(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);stage=p/'stage';core=stage/'runtime/session-deletion/core.mjs';core.parent.mkdir(parents=True);core.write_text('export const deletionCore=1;');prefix=p/'prefix';prefix.mkdir();(prefix/'package.json').write_text('{"type":"module"}')
   loader=v.memory_loader(stage,prefix,{v.SESSION:'const actual=1; export {actual};',v.ATTACHMENT:'const attachment=1; export {attachment};'})
   for value in['const actual=1','const attachment=1','deletionCore=1','reviewed.native.loadInternals','PUBLICATION_NATIVE_HOOK']:self.assertIn(value,loader)
   self.assertNotIn('writeFile',loader)
   node=Path('E:/default-workspace/tools/node-v24.22.3-win-x64/node.exe')
   if node.is_file():
    run=subprocess.run([str(node),'--check','--input-type=module','-'],input=loader,capture_output=True,text=True,timeout=10);self.assertEqual(run.returncode,0,run.stderr)
 def test_missing_preload_control_requires_exact_error_record(self):
  good={'name':'Error','code':'ERR_INVALID_MODULE','message':'No such binding was linked: dsh_ohos_publication','version':'v24.22.3'}
  row={'exitCode':1,'stdout':json.dumps(good),'stderr':''}
  self.assertTrue(v.missing_binding_pass(row))
  for key,value in[('name','SyntaxError'),('name','TypeError'),('code','ERR_MODULE_NOT_FOUND'),('message','No such binding was linked: unrelated'),('message','No such module: dsh_ohos_publication'),('message','No such binding was linked: dsh_ohos_publication_extra'),('version','v24.22.1')]:
   with self.subTest(key=key,value=value):self.assertFalse(v.missing_binding_pass({**row,'stdout':json.dumps({**good,key:value})}))
  for key in good:self.assertFalse(v.missing_binding_pass({**row,'stdout':json.dumps({k:value for k,value in good.items()if k!=key})}))
  for stdout in['',row['stdout']+'\n'+row['stdout'],'noise\n'+row['stdout'],json.dumps([good]),'null']:
   self.assertFalse(v.missing_binding_pass({**row,'stdout':stdout}))
  self.assertFalse(v.missing_binding_pass({**row,'exitCode':0}))
  self.assertFalse(v.missing_binding_pass({'exitCode':1,'stderr':"Error: No such binding was linked: dsh_ohos_publication\n code: 'ERR_INVALID_MODULE'"}))
 def test_actual_official_node_without_binding(self):
  node=Path('E:/default-workspace/tools/node-v24.22.3-win-x64/node.exe')
  if not node.is_file():self.skipTest('Official Windows Node 24.22.3 not installed')
  run=subprocess.run([str(node),'-e',v.MISSING_BINDING_SCRIPT],capture_output=True,text=True,timeout=10,env={k:value for k,value in v.os.environ.items()if k not in['NODE_OPTIONS','NODE_PATH','LD_PRELOAD']})
  self.assertEqual(run.returncode,1,run.stderr);self.assertEqual(run.stderr,'')
  self.assertEqual(json.loads(run.stdout),{'name':'Error','code':'ERR_INVALID_MODULE','message':'No such binding was linked: dsh_ohos_publication','version':'v24.22.3'})
  self.assertTrue(v.missing_binding_pass({'exitCode':run.returncode,'stdout':run.stdout,'stderr':run.stderr}))
 def test_global_and_user_npm_configs_are_distinct(self):
  e=v.clean_env(Path('/tools'),Path('/private'))
  self.assertEqual(e['NPM_CONFIG_USERCONFIG'],'/dev/null')
  self.assertEqual(e['NPM_CONFIG_GLOBALCONFIG'],str(Path('/private')/'empty-global.npmrc'))
  self.assertNotEqual(e['NPM_CONFIG_USERCONFIG'],e['NPM_CONFIG_GLOBALCONFIG'])
 def test_environment_drops_node_injection_credentials(self):
  with patch.dict(v.os.environ,{'API_KEY':'fixture','NODE_OPTIONS':'evil','LD_PRELOAD':'evil'},clear=True):
   e=v.clean_env(Path('/tools'),Path('/private'));self.assertNotIn('API_KEY',e);self.assertNotIn('LD_PRELOAD',e);self.assertNotIn('NODE_OPTIONS',e)
if __name__=='__main__':unittest.main(verbosity=2)
