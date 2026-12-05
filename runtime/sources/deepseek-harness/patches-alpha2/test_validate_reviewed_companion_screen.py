#!/usr/bin/env python3
"""Pure screen atomic gate tests; no prefix execution."""
import importlib.util,json,os
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
s=importlib.util.spec_from_file_location('screen',Path(__file__).with_name('validate-reviewed-companion-screen.py'));v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class ScreenTests(unittest.TestCase):
 def record(self,negative=False):
  n=int(negative);return{'exitCode':n,'hits':{'llm':1,'deep':1,'pi':1,'sdk':1},'fetch':{'deepFetch':1,'piFetch':2},'counts':{'tests':2,'pass':2-n,'fail':n,'cancelled':0,'skipped':0,'todo':0},'failedTests':[v.FAILED]if negative else[]}
 def test_exact_two_cases_sdk_fetch_and_negative_identity(self):
  for negative in[False,True]:
   good=self.record(negative);self.assertTrue(v.accepted(good,negative))
   for key in good['counts']:self.assertFalse(v.accepted({**good,'counts':{**good['counts'],key:good['counts'][key]+1}},negative))
   for key in good['hits']:self.assertFalse(v.accepted({**good,'hits':{**good['hits'],key:0}},negative))
   self.assertFalse(v.accepted({**good,'fetch':{'deepFetch':0,'piFetch':2}},negative));self.assertFalse(v.accepted({**good,'failedTests':['module error']},negative))
 def test_two_exact_negative_edits_no_cumulative(self):
  source='image.width < 1 || image.width > 512 || image.height < 1 || image.height > 512\nimage.width * image.height > budget.maxPixels ||'
  out=v.negative_source(source);self.assertIn('> 513',out);self.assertIn('false ||',out)
  for bad in['',source+source]:
   with self.assertRaises(ValueError):v.negative_source(bad)
 def test_complete_candidate_scopes(self):
  self.assertEqual([s[1]for s in v.STAGES],['companion-screen-image.diff','companion-screen-piai-image.diff','companion-agent-model-call.diff'])
  self.assertEqual(v.STAGES[0][3],{v.LLM,v.DEEP});self.assertEqual(v.STAGES[1][3],{v.LLM,v.PI});self.assertEqual(v.STAGES[2][3],{v.LLM})
 def test_fixture_actual_facade_sdk_and_seams(self):
  source=v.FIXTURE.read_text();self.assertEqual(source.count("test('"),2)
  for token in['new LlmRuntime(ctx)','llm.registerAdapter','llm.prepareCompanionAuxiliaryCall','sdk.streamSimple','COMPANION_LOOKUP_INPUT_LIMIT','e.cause===reason','metrics.deepFetch++','metrics.piFetch++']:self.assertIn(token,source)
  self.assertNotIn('E:/',source)
 def test_full_source_and_sdk_hook(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);(p/'package.json').write_text('{"type":"module"}')
   source=v.script_for(p,{v.LLM:'export const actual=1;','node_modules/dep.js':'export const prior=1;'})
   for text in['actual=1','prior=1','openai-completions.js','REVIEWED_SCREEN_HOOK','Object.values(hits)']:self.assertIn(text,source)
 def test_real_tap_hook_and_fetch_evidence_parser(self):
  good=self.record(True);out='not ok 2 - '+v.FAILED+'\n'+'\n'.join('# %s %s'%row for row in good['counts'].items())+'\n# REVIEWED_SCREEN_HOOK '+json.dumps({'hits':good['hits']})+'\n# # REVIEWED_SCREEN_FETCH '+json.dumps(good['fetch'])+'\n';run=v.subprocess.CompletedProcess(['node'],1,out,'')
  with patch.object(v.subprocess,'run',return_value=run):self.assertTrue(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),True))
  with patch.dict(os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil'},clear=True):self.assertNotIn('API_KEY',v.environment(Path.cwd()));self.assertNotIn('NODE_OPTIONS',v.environment(Path.cwd()))
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),True))
if __name__=='__main__':unittest.main(verbosity=2)
