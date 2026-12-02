#!/usr/bin/env python3
"""Pure runtime-capability route gate tests; no runtime prefix execution."""
import importlib.util,json,os
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
s=importlib.util.spec_from_file_location('caps',Path(__file__).with_name('validate-reviewed-ohos-runtime-capabilities.py'));v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class CapabilityTests(unittest.TestCase):
 def record(self,inverse=False):
  n=int(inverse);return{'exitCode':n,'jsonlHookHits':1,'routeHookHits':1,'counts':{'tests':2,'pass':2-n,'fail':n,'cancelled':0,'skipped':0,'todo':0},'failedTests':[v.FAILED]if inverse else[]}
 def test_two_actual_cases_inverse_exact_name_and_hooks(self):
  for inverse in[False,True]:
   good=self.record(inverse);self.assertTrue(v.accepted(good,inverse))
   for key in good['counts']:self.assertFalse(v.accepted({**good,'counts':{**good['counts'],key:good['counts'][key]+1}},inverse))
   for key,value in[('jsonlHookHits',0),('routeHookHits',0),('failedTests',['unrelated error']),('error','timeout')]:self.assertFalse(v.accepted({**good,key:value},inverse))
 def test_required_predecessors_not_marker_selfproof(self):
  rows=[{'patch':name,'status':'applies'}for name in v.REQUIRED];v.require_predecessors(rows)
  for bad in[[],rows[:1],[*rows,rows[0]],[{'patch':name,'status':'blocked'}for name in v.REQUIRED]]:
   with self.assertRaises(ValueError):v.require_predecessors(bad)
 def test_inverse_exact_and_duplicate_rejected(self):
  self.assertEqual(v.undo('before-added-after',[('before-after','before-added-after')]),'before-after')
  for text in['missing','twicetwice']:
   with self.assertRaises(ValueError):v.undo(text,[('old','twice')])
 def test_actual_fixture_route_constructor_controls(self):
  source=v.FIXTURE.read_text(encoding='utf-8')
  for text in['new JsonlSessionPersistence','apply(ctx);await ctx.fiber','route.handler','Object.isFrozen','no-store','main-thread','unknown']:self.assertIn(text,source)
  self.assertNotIn('E:/',source);self.assertNotIn('runtimeCapabilities(',source)
 def test_full_source_and_route_hook_loader(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);(p/'package.json').write_text('{"type":"module"}')
   source=v.script_for(p,{v.TARGET:'export const actual=1;','node_modules/dep.js':'export const predecessor=1;'},p/'work')
   for text in['actual=1','predecessor=1','routeHookHits','jsonlHookHits','REVIEWED_CAPS_ROUTE_URL','dsh-go-deletion.mjs']:self.assertIn(text,source)
 def test_tap_timeout_environment(self):
  good=self.record(True);out='not ok 1 - '+v.FAILED+'\n'+'\n'.join('# %s %s'%row for row in good['counts'].items())+'\n# REVIEWED_CAPS_HOOK {"jsonlHookHits":1,"routeHookHits":1}\n';run=v.subprocess.CompletedProcess(['node'],1,out,'')
  with patch.object(v.subprocess,'run',return_value=run):self.assertTrue(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),True))
  with patch.dict(os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil'},clear=True):self.assertNotIn('API_KEY',v.environment(Path.cwd()));self.assertNotIn('NODE_OPTIONS',v.environment(Path.cwd()))
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),True))
  with self.assertRaises(Exception):v.absolute('relative')
if __name__=='__main__':unittest.main(verbosity=2)
