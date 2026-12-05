#!/usr/bin/env python3
"""Pure publication validator contracts; no runtime prefix execution."""
import importlib.util,json,os
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
s=importlib.util.spec_from_file_location('pub',Path(__file__).with_name('validate-reviewed-ohos-publication.py'));v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class PublicationTests(unittest.TestCase):
 def record(self,stage):
  n=v.CASES[stage][3]
  return{'exitCode':0,'moduleHookHits':{'session':1}if stage=='session'else{'session':1,'attachment':1},'companionHookHits':1,'counts':{'tests':n,'pass':n,'fail':0,'cancelled':0,'skipped':0,'todo':0}}
 def test_exact_finite_counts_and_hooks(self):
  for stage in v.CASES:
   good=self.record(stage);self.assertTrue(v.accepted(good,stage))
   for key in good['counts']:self.assertFalse(v.accepted({**good,'counts':{**good['counts'],key:good['counts'][key]+1}},stage))
   for key,value in[('companionHookHits',0),('moduleHookHits',{}),('exitCode',1),('error','native binding absent')]:self.assertFalse(v.accepted({**good,key:value},stage))
 def test_original_complete_manifest(self):
  self.assertEqual(v.CASES['session'][2],{v.SESSION:5})
  self.assertEqual(v.CASES['atomic'][2],{v.SESSION:1,v.ATTACHMENT:1})
 def test_module_format_respects_real_package_type(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);pkg=p/'node_modules/example';pkg.mkdir(parents=True);(pkg/'package.json').write_text('{"type":"commonjs"}')
   self.assertEqual(v.module_format(p,'node_modules/example/index.js'),'commonjs')
   (pkg/'package.json').write_text('{"type":"module"}');self.assertEqual(v.module_format(p,'node_modules/example/index.js'),'module')
   self.assertEqual(v.module_format(p,'node_modules/example/worker.cjs'),'commonjs')
 def test_memory_companion_and_exports_preserve_full_sources(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);(p/'package.json').write_text('{"type":"module"}')
   script,inst=v.script_for(p,{v.SESSION:'export const session=1;',v.ATTACHMENT:'export const attachment=1;','node_modules/dep.js':'export const predecessor=1;'},'atomic',p/'work')
   for text in['session=1','attachment=1','predecessor=1','dsh-go-deletion.mjs','companionHits!==1']:self.assertIn(text,script)
   self.assertEqual(len(inst),2);self.assertTrue(all(r['appendExports']==['publishOhosExclusive']for r in inst))
 def test_supported_node_matches_alpha2_range(self):
  for text in['v24.22.3','v24.22.10','v24.23.0','v26.13.1','v27.0.0']:self.assertTrue(v.supported_node(text),text)
  for text in['v24.22.1','v25.0.0','v26.12.0','24.22.3','v26.13.1-rc']:self.assertFalse(v.supported_node(text),text)
 def test_fixture_finite_only_and_cleanup(self):
  text=v.FIXTURE.read_text(encoding='utf-8');self.assertIn("{code:'EAGAIN'}",text);self.assertIn('await a.close()',text);self.assertIn('ERR_OHOS_PUBLICATION_PRELOAD_MISSING',text)
  self.assertNotIn('process._linkedBinding',text)
 def test_tap_parser_and_env_timeout(self):
  record=self.record('atomic');out='\n'.join('# %s %s'%row for row in record['counts'].items())+'\n# REVIEWED_PUBLICATION_HOOK '+json.dumps({k:record[k]for k in['moduleHookHits','companionHookHits']})+'\n';run=v.subprocess.CompletedProcess(['node'],0,out,'')
  with patch.object(v.subprocess,'run',return_value=run):self.assertTrue(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),'atomic'))
  with patch.dict(os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil'},clear=True):self.assertEqual(v.environment(Path.cwd())['PATH'],'fixture');self.assertNotIn('API_KEY',v.environment(Path.cwd()))
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),'session'))
if __name__=='__main__':unittest.main(verbosity=2)
