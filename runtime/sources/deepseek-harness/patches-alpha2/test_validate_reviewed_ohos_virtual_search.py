#!/usr/bin/env python3
"""Pure virtual/search validator contracts; no runtime prefix execution."""
import importlib.util,json,os
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
s=importlib.util.spec_from_file_location('vs',Path(__file__).with_name('validate-reviewed-ohos-virtual-search.py'));v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class VirtualSearchTests(unittest.TestCase):
 def record(self,stage,fixed):
  n=0 if fixed else 2
  return{'exitCode':int(n>0),'moduleHookHits':{'bash':1,'ripgrep':1}if stage=='virtual'else{'search':1,'ripgrep':1},'counts':{'tests':3,'pass':3-n,'fail':n,'cancelled':0,'skipped':0,'todo':0},'failedTests':[]if fixed else v.FAILURES[stage]}
 def test_exact_stage_contract(self):
  for stage in v.CASES:
   for fixed in[False,True]:
    good=self.record(stage,fixed);self.assertTrue(v.accepted(good,stage,fixed))
    for key in good['counts']:self.assertFalse(v.accepted({**good,'counts':{**good['counts'],key:good['counts'][key]+1}},stage,fixed))
    for key,value in[('moduleHookHits',{}),('failedTests',['environment import failed']),('error','timeout')]:self.assertFalse(v.accepted({**good,key:value},stage,fixed))
 def test_complete_new_package_target_manifest(self):
  self.assertEqual(v.CASES['virtual'][2],{v.BASH:2,v.RG:1});self.assertEqual(v.CASES['confinement'][2],{v.SEARCH:1})
  self.assertIn('dsh-util-ripgrep',v.RG)
 def test_inverse_unique_exact_hunks(self):
  self.assertEqual(v.inverse('first-after-second-after',[('first-before','first-after'),('second-before','second-after')]),'first-before-second-before')
  for source in['missing','afterafter']:
   with self.assertRaises(ValueError):v.inverse(source,[('before','after')])
 def test_real_nonoh_spawn_path_in_fixture(self):
  source=v.FIXTURE.read_text(encoding='utf-8')
  self.assertIn("const executable=await rg.resolveRgPath()",source)
  self.assertIn("[executable,'--no-config','--files']",source)
  self.assertIn("prepare(){assert.fail('non-OH must not prepare OH ticket');}",source)
  self.assertIn('spawned.argv,ticket',source);self.assertIn('workspaceRoot:root',source)
  self.assertNotIn('new Function',source)
 def test_whole_source_loader_and_module_formats(self):
  with tempfile.TemporaryDirectory()as root:
   prefix=Path(root);(prefix/'package.json').write_text('{"type":"module"}')
   source=v.script_for(prefix,{v.BASH:'export const body=1;',v.RG:'export const resolver=1;','node_modules/dep.js':'export const predecessor=1;'},'virtual')
   for text in['body=1','resolver=1','predecessor=1','hits','bashDescription']:self.assertIn(text,source)
   (prefix/'package.json').write_text('{}');self.assertEqual(v.module_format(prefix,'node_modules/dep.js'),'commonjs')
 def test_actual_tap_counts_and_hook_records(self):
  for stage in v.CASES:
   rec=self.record(stage,False);output='\n'.join('not ok %s - %s'%(i+1,name)for i,name in enumerate(rec['failedTests']))+'\n'
   output+='\n'.join('# %s %s'%row for row in rec['counts'].items())+'\n# REVIEWED_VIRTUAL_HOOK '+json.dumps({'moduleHookHits':rec['moduleHookHits']})+'\n'
   run=v.subprocess.CompletedProcess(['node'],1,output,'')
   with patch.object(v.subprocess,'run',return_value=run):result=v.execute(Path('/node'),'',Path.cwd(),1)
   self.assertTrue(v.accepted(result,stage,False))
 def test_environment_timeout_absolute(self):
  with patch.dict(os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil'},clear=True):self.assertNotIn('API_KEY',v.environment(Path.cwd()));self.assertNotIn('NODE_OPTIONS',v.environment(Path.cwd()))
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),'virtual',False))
  with self.assertRaises(Exception):v.absolute('relative')
if __name__=='__main__':unittest.main(verbosity=2)
