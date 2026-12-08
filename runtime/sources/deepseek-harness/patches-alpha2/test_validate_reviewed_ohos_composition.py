#!/usr/bin/env python3
"""Pure full composition gate contracts; no runtime prefix execution."""
import importlib.util,json,os
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
s=importlib.util.spec_from_file_location('composition',Path(__file__).with_name('validate-reviewed-ohos-composition.py'));v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class CompositionTests(unittest.TestCase):
 def record(self,mode,fixed):
  n=0 if fixed else len(v.FAILURES[mode])
  return{'exitCode':int(n>0),'targetHookHits':[1]*len(v.MODES[mode]),'counts':{'tests':4,'pass':4-n,'fail':n,'cancelled':0,'skipped':0,'todo':0},'failedTests':[]if fixed else v.FAILURES[mode]}
 def test_twelve_cases_exact_failure_contract(self):
  self.assertEqual(len(v.MODES)*4,12)
  for mode in v.MODES:
   for fixed in[False,True]:
    good=self.record(mode,fixed);self.assertTrue(v.accepted(good,mode,fixed))
    for key in good['counts']:self.assertFalse(v.accepted({**good,'counts':{**good['counts'],key:good['counts'][key]+1}},mode,fixed))
    self.assertFalse(v.accepted({**good,'targetHookHits':[0]},mode,fixed));self.assertFalse(v.accepted({**good,'failedTests':['import failed']},mode,fixed));self.assertFalse(v.accepted({**good,'error':'timeout'},mode,fixed))
 def test_four_responsibilities_replacement_not_skip(self):
  self.assertEqual(v.TARGETS,{v.SHARP:1,v.SPEECH:1,v.OFFICE:2,v.SKILL:1})
  self.assertNotIn(v.OLD,v.TARGETS)
  self.assertIn('dsh-office-kit',v.OFFICE)
 def test_inverse_exact_all_hunks(self):
  self.assertEqual(v.inverse('afterA-afterB',[('beforeA','afterA'),('beforeB','afterB')]),'beforeA-beforeB')
  for bad in['missing','afterafter']:
   with self.assertRaises(ValueError):v.inverse(bad,[('before','after')])
 def test_fixture_real_owner_calls_and_control_boundaries(self):
  source=v.FIXTURE.read_text(encoding='utf-8')
  for token in['new OfficeKit(ctx,Config','f.kit.render(','provider.list(','provider.get(','attachment.requireSharp()','speech.resolveRuntime(']:self.assertIn(token,source)
  self.assertIn("['authorize','workspace-stat','fs-resolve','fs-stat','fs-read','workspace-stat']",source)
  self.assertIn('metadata',source)
  self.assertNotIn('OfficeKit.prototype.',source);self.assertNotIn('new Function',source)
 def test_loader_target_hooks_exports_and_predecessors(self):
  with tempfile.TemporaryDirectory()as root:
   prefix=Path(root);(prefix/'package.json').write_text('{"type":"module"}')
   source,inst=v.script_for(prefix,{v.SHARP:'export const sharp=1;',v.SPEECH:'export const speech=1;','node_modules/dep.js':'export const predecessor=1;'},'sharp-speech')
   for text in['sharp=1','speech=1','predecessor=1','requireSharp','resolveRuntime','hits.some(n=>n!==1)']:self.assertIn(text,source)
   self.assertEqual(len(inst),2)
 def test_real_tap_parser_regression(self):
  for mode in v.MODES:
   rec=self.record(mode,False);out='\n'.join('not ok %s - %s'%(i+1,name)for i,name in enumerate(rec['failedTests']))+'\n'+'\n'.join('# %s %s'%row for row in rec['counts'].items())+'\n# REVIEWED_COMPOSITION_HOOK '+json.dumps({'targetHookHits':rec['targetHookHits']})+'\n'
   run=v.subprocess.CompletedProcess(['node'],1,out,'')
   with patch.object(v.subprocess,'run',return_value=run):self.assertTrue(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),mode,False))
 def test_environment_timeout_and_absolute(self):
  with patch.dict(os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil'},clear=True):self.assertNotIn('API_KEY',v.environment(Path.cwd()));self.assertNotIn('NODE_OPTIONS',v.environment(Path.cwd()))
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),'methods',False))
  with self.assertRaises(Exception):v.absolute('relative')
if __name__=='__main__':unittest.main(verbosity=2)
