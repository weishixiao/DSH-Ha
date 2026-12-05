#!/usr/bin/env python3
"""Pure formal Office lazy evidence tests; no runtime prefix execution."""
import importlib.util,json,os
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
s=importlib.util.spec_from_file_location('office',Path(__file__).with_name('validate-reviewed-office-lazy.py'));v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class OfficeLazyTests(unittest.TestCase):
 def record(self,mode):
  n=v.MODES[mode]
  return{'exitCode':0,'targetHookHits':1,'counts':{'tests':n,'pass':n,'fail':0,'cancelled':0,'skipped':0,'todo':0},'measurement':{'mode':mode,'resolves':0 if mode=='precancel'else 1 if mode=='memo'else 2,'loads':0 if mode=='precancel'else 1,'sourceReads':0,'slots':0,'factoryCalls':0}}
 def test_exact_six_cases_counters_and_hooks(self):
  self.assertEqual(sum(v.MODES.values()),6)
  for mode in v.MODES:
   good=self.record(mode);self.assertTrue(v.accepted(good,mode))
   for key in good['counts']:self.assertFalse(v.accepted({**good,'counts':{**good['counts'],key:good['counts'][key]+1}},mode))
   for key in['resolves','loads','sourceReads','slots','factoryCalls']:self.assertFalse(v.accepted({**good,'measurement':{**good['measurement'],key:good['measurement'][key]+1}},mode))
   self.assertFalse(v.accepted({**good,'targetHookHits':0},mode));self.assertFalse(v.accepted({**good,'error':'timeout'},mode))
 def test_actual_replacement_identity_and_missing_old_not_sufficient(self):
  lock=v.LOCK.read_bytes()
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);new=p/'node_modules/@deepseek-ai/dsh-office-kit';new.mkdir(parents=True);(new/'package.json').write_text('{"name":"@deepseek-ai/dsh-office-kit","version":"0.2.3-alpha.2"}');(p/'package-lock.json').write_bytes(lock)
   result=v.check_identity(p);self.assertTrue(result['originalTargetAbsent']);self.assertEqual(result['version'],'0.2.3-alpha.2')
   (new/'package.json').write_text('{"name":"@deepseek-ai/dsh-office-kit","version":"wrong"}')
   with self.assertRaises(ValueError):v.check_identity(p)
 def test_real_fixture_adapts_four_methods_and_does_not_patch_service(self):
  source=v.FIXTURE.read_text(encoding='utf-8')
  self.assertIn("['convert','renderImages','convertTo','recalculate']",source)
  self.assertIn('new OfficeKit(ctx,Config',source);self.assertIn('const a=service.loadKit(),b=service.loadKit()',source)
  self.assertIn('assert.equal(a,b)',source);self.assertIn("ERR_MODULE_NOT_FOUND",source)
  self.assertNotIn('OfficeKit.prototype.',source);self.assertNotIn('service.loadKit=',source)
 def test_full_overlay_hook_and_no_source_instrumentation(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);(p/'package.json').write_text('{"type":"module"}')
   script=v.script_for(p,{v.TARGET:'export const real=1;','node_modules/dep.js':'export const predecessor=1;'},'precancel',p/'work')
   self.assertIn('real=1',script);self.assertIn('predecessor=1',script);self.assertIn('hits!==1',script)
   self.assertNotIn('export { OfficeKit',script)
 def test_tap_measurement_unique_and_parsed(self):
  for mode in v.MODES:
   rec=self.record(mode);out='\n'.join('# %s %s'%row for row in rec['counts'].items())+'\n# REVIEWED_OFFICE_HOOK {"targetHookHits":1}\n# # REVIEWED_OFFICE_MEASURE '+json.dumps(rec['measurement'])+'\n';run=v.subprocess.CompletedProcess(['node'],0,out,'')
   with patch.object(v.subprocess,'run',return_value=run):self.assertTrue(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),mode))
   run.stdout+='# REVIEWED_OFFICE_HOOK {}\n'
   with patch.object(v.subprocess,'run',return_value=run):self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),mode))
 def test_environment_and_timeout(self):
  with patch.dict(os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil'},clear=True):self.assertNotIn('API_KEY',v.environment(Path.cwd()));self.assertNotIn('NODE_OPTIONS',v.environment(Path.cwd()))
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),'memo'))
  with self.assertRaises(Exception):v.absolute('relative')
if __name__=='__main__':unittest.main(verbosity=2)
