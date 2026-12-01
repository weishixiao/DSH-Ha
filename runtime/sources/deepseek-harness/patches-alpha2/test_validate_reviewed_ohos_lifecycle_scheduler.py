#!/usr/bin/env python3
"""Pure finite scheduler gate tests; no runtime prefix execution."""
import importlib.util,json,os
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
s=importlib.util.spec_from_file_location('lc',Path(__file__).with_name('validate-reviewed-ohos-lifecycle-scheduler.py'));v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class LifecycleSchedulerTests(unittest.TestCase):
 def record(self,negative=False):
  n=int(negative);return{'exitCode':n,'pipelineHookHits':1,'counts':{'tests':3,'pass':3-n,'fail':n,'cancelled':0,'skipped':0,'todo':0},'failedTests':[v.FAILED_TEST]if negative else[]}
 def test_exact_three_cases_negative_identity_and_hook(self):
  for neg in[False,True]:
   good=self.record(neg);self.assertTrue(v.accepted(good,neg))
   for key in good['counts']:self.assertFalse(v.accepted({**good,'counts':{**good['counts'],key:good['counts'][key]+1}},neg))
   for key,value in[('pipelineHookHits',0),('failedTests',['environment error']),('error','timeout')]:self.assertFalse(v.accepted({**good,key:value},neg))
 def test_same_layer_negative_only_durable_consumption(self):
  source='before;'+v.NEGATIVE_TOKEN+'after;';negative=v.negative_source(source)
  self.assertEqual(negative,'before;{after;')
  for bad in['',source+source]:
   with self.assertRaises(ValueError):v.negative_source(bad)
 def test_frozen_five_sources_and_complete_six_manifest(self):
  self.assertEqual(len(v.STAGES),5);self.assertEqual(len(v.TARGETS),6);self.assertEqual(sum(v.TARGETS.values()),15)
  self.assertEqual(v.STAGES[2][1],'companion-phone-memory-request.diff');self.assertTrue(all(len(row[2])==64 for row in v.STAGES))
 def test_public_fixture_real_calls_and_no_source_flags(self):
  source=v.FIXTURE.read_text(encoding='utf-8');self.assertEqual(source.count("test('"),3)
  self.assertIn('executeToolBatch(',source)
  self.assertIn('tools:{dshGoCompanionResults:undefined}',source)
  self.assertIn('f.events[1].data,f.durable',source);self.assertIn('sourceEventSeqs',source);self.assertIn('f.controller.abort(reason)',source)
  self.assertNotIn('new Function',source)
 def test_full_overlay_format_and_pipeline_hook(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);(p/'package.json').write_text('{"type":"module"}')
   source=v.script_for(p,{v.PIPELINE:'export const actual=1;','node_modules/dependency.js':'export const predecessor=1;'})
   for text in['actual=1','predecessor=1','hits!==1','LIFECYCLE_PIPELINE_URL']:self.assertIn(text,source)
 def test_tap_regression_and_environment(self):
  rec=self.record(True);out='not ok 1 - '+v.FAILED_TEST+'\n'+'\n'.join('# %s %s'%row for row in rec['counts'].items())+'\n# REVIEWED_LIFECYCLE_HOOK {"pipelineHookHits":1}\n';run=v.subprocess.CompletedProcess(['node'],1,out,'')
  with patch.object(v.subprocess,'run',return_value=run):self.assertTrue(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),True))
  with patch.dict(os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil'},clear=True):self.assertNotIn('API_KEY',v.environment(Path.cwd()));self.assertNotIn('NODE_OPTIONS',v.environment(Path.cwd()))
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),True))
  with self.assertRaises(Exception):v.absolute('relative')
if __name__=='__main__':unittest.main(verbosity=2)
