#!/usr/bin/env python3
"""Pure empty-models gate tests, no runtime prefix execution."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
spec=importlib.util.spec_from_file_location('empty',Path(__file__).with_name('validate-reviewed-empty-models.py'))
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
class EmptyModelsTests(unittest.TestCase):
 def record(self,fixed=False):
  n=0 if fixed else 4
  return {'exitCode':0 if fixed else 1,'moduleHookHits':1,'counts':{'tests':7,'pass':7-n,'fail':n,'cancelled':0,'skipped':0,'todo':0},'failedTests':[] if fixed else v.FAILED_NAMES}
 def test_exact_public_counts_failure_identity_and_hooks(self):
  for fixed in [False,True]:
   good=self.record(fixed);self.assertTrue(v.accepted(good,fixed))
   for key in good['counts']:
    self.assertFalse(v.accepted({**good,'counts':{**good['counts'],key:good['counts'][key]+1}},fixed))
   self.assertFalse(v.accepted({**good,'moduleHookHits':0},fixed))
   self.assertFalse(v.accepted({**good,'failedTests':['unrelated environment failure']},fixed))
   self.assertFalse(v.accepted({**good,'error':'missing fixture'},fixed))
 def test_inverse_is_exact_and_matches_each_hunk_once(self):
  hunks=[('beforeA','afterA'),('beforeB','afterB')]
  self.assertEqual(v.inverse_hunks('afterA-afterB',hunks),'beforeA-beforeB')
  for bad in ['missing','afterA-afterA-afterB']:
   with self.assertRaises(ValueError):v.inverse_hunks(bad,hunks)
 def test_original_public_fixture_and_network_setup_not_rewritten(self):
  source=v.FIXTURE.read_text(encoding='utf-8');self.assertEqual(source.count("test('"),7)
  self.assertIn('ctx.plugin(LlmRuntime)',source);self.assertIn('adapter.snapshot.models',source)
  self.assertIn("prepareCall(route, 'fixture-model')",source)
  network=v.NETWORK.read_text(encoding='utf-8');self.assertIn('setGlobalDispatcher(dispatcher)',network)
 def test_script_preserves_full_overlay_and_network_import_order(self):
  script=v.script_for(Path.cwd(),{v.TARGET:'export const actual=1;','node_modules/dep.js':'export const predecessor=1;'},Path.cwd())
  self.assertIn('actual=1',script);self.assertIn('predecessor=1',script)
  self.assertLess(script.index(v.NETWORK.as_uri()),script.index(v.FIXTURE.as_uri()))
  self.assertIn('DSH_PREFIX',script);self.assertIn('hits!==1',script)
 def test_real_tap_regression_parsing(self):
  for fixed in [False,True]:
   rec=self.record(fixed);text='TAP version 13\n'
   text+='\n'.join('not ok %s - %s'%(i+1,name) for i,name in enumerate(rec['failedTests']))+'\n'
   text+='\n'.join('# %s %s'%row for row in rec['counts'].items())+'\n# REVIEWED_EMPTY_HOOK {"moduleHookHits":1}\n'
   run=v.subprocess.CompletedProcess(['node'],rec['exitCode'],text,'')
   with patch.object(v.subprocess,'run',return_value=run):result=v.execute(Path('/node'),'',Path.cwd(),1)
   self.assertTrue(v.accepted(result,fixed))
 def test_environment_and_timeout(self):
  with patch.dict(os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil','DSH_PREFIX':'evil'},clear=True):self.assertEqual(v.environment(),{'PATH':'fixture'})
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):
   self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1)))
  with self.assertRaises(Exception):v.absolute('relative')
if __name__=='__main__':unittest.main(verbosity=2)
