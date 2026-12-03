#!/usr/bin/env python3
"""Pure PM acceptance contracts; no runtime prefix execution."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
spec=importlib.util.spec_from_file_location('pm',Path(__file__).with_name('validate-reviewed-ohos-pm.py'))
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
class PMTests(unittest.TestCase):
 def record(self,negative=False):
  n=int(negative)
  return {'exitCode':n,'moduleHookHits':{'manager':1,'boot':1},'profileRecovery':{'loadProfile':2,'loadProfileDirectory':1,'total':3},'counts':{'tests':4,'pass':4-n,'fail':n,'cancelled':0,'skipped':0,'todo':0},'failedTests':[v.ROLLBACK_TEST] if n else []}
 def test_exact_arms(self):
  for neg in [False,True]:
   good=self.record(neg);self.assertTrue(v.accepted(good,neg))
   self.assertFalse(v.accepted({**good,'failedTests':['warning evidence']},neg))
   for key in good['counts']:
    bad={**good,'counts':{**good['counts'],key:good['counts'][key]+1}};self.assertFalse(v.accepted(bad,neg))
   self.assertFalse(v.accepted({**good,'moduleHookHits':{'manager':0,'boot':1}},neg))
 def test_same_layer_exact_negative(self):
  source='before;'+v.RECONCILE+'after;'
  self.assertIn('this.ownerContext.root',v.negative_source(source,'wrong-root'))
  self.assertNotIn(v.RECONCILE,v.negative_source(source,'missing-reconcile'))
  for bad in ['',source+source]:
   with self.assertRaises(ValueError):v.negative_source(bad,'wrong-root')
 def test_complete_candidate_manifest(self):
  self.assertEqual(len(v.CASES),4);self.assertEqual(len(v.TARGETS),4)
  self.assertTrue(any('profile-boot-' in r for r in v.TARGETS))
 def test_overlay_export_and_source_preserved(self):
  source='export const actual=1;'
  script=v.script_for(Path.cwd(),{v.BOOT:source,v.MANAGER:'export const manager=1;','node_modules/dep.js':'export const predecessor=1;'},Path.cwd())
  self.assertIn('linkedProfileRoots',script);self.assertIn('predecessor=1',script)
  self.assertIn('hits.manager!==1',script);self.assertIn('hits.boot!==1',script)
 def test_fixture_real_mutation_and_generation_contract(self):
  s=v.FIXTURE.read_text(encoding='utf-8');self.assertEqual(s.count("test('"),4)
  self.assertIn('await reconcileProfilePatches(ctx,next',s)
  self.assertIn("value,'mutated'",s);self.assertIn("value,'before'",s)
  self.assertIn('linkedProfileRoots({dir},profiles)',s);self.assertIn('fsState.active=false',s)
  self.assertNotIn('new Function',s);self.assertNotIn('junction',s)
 def test_clean_environment(self):
  with patch.dict(os.environ,{'PATH':'fixture','NODE_OPTIONS':'evil','API_KEY':'fixture'},clear=True):self.assertEqual(v.environment(),{'PATH':'fixture'})
 def test_hash_and_timeout(self):
  with tempfile.TemporaryDirectory() as root:
   p=Path(root);before=v.fingerprint(p);(p/'x').write_text('a');self.assertNotEqual(before,v.fingerprint(p))
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):
   self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),True))
 def test_profile_recovery_exact_sequence_and_real_tap_regression(self):
  source=v.FIXTURE.read_text(encoding='utf-8')
  self.assertIn("f.calls.push(['entry','loadProfile'])",source)
  self.assertIn("f.calls.push(['entry','loadProfileDirectory'])",source)
  self.assertIn("['entry','loadProfile'],['recover',f.dir],['recover',f.dir]",source)
  for negative in [False,True]:
   record=self.record(negative)
   stdout='TAP version 13\n'+('not ok 4 - '+v.ROLLBACK_TEST+'\n' if negative else '')
   stdout+='\n'.join('# %s %s'%row for row in record['counts'].items())+'\n'
   stdout+='# REVIEWED_PM_HOOK '+json.dumps({'moduleHookHits':record['moduleHookHits']})+'\n'
   stdout+='# # REVIEWED_PM_RECOVERY '+json.dumps(record['profileRecovery'])+'\n'
   run=v.subprocess.CompletedProcess(['node'],record['exitCode'],stdout,'')
   with patch.object(v.subprocess,'run',return_value=run):parsed=v.execute(Path('/node'),'',Path.cwd(),1)
   self.assertTrue(v.accepted(parsed,negative))
   self.assertFalse(v.accepted({**parsed,'profileRecovery':{'loadProfile':1,'loadProfileDirectory':1,'total':2}},negative))
   # The actual failed run had an additional profile-entry failure; never accept it as the rollback negative.
   extra={**parsed,'counts':{**parsed['counts'],'pass':2,'fail':2},'failedTests':['actual profile entry points recover before reading profile and boot service remains live',v.ROLLBACK_TEST]}
   self.assertFalse(v.accepted(extra,True))
 def test_relative_rejected(self):
  with self.assertRaises(Exception):v.absolute('relative')
 def test_public_operations_evidence_is_required_and_bound_to_source(self):
  source='actual public module'
  evidence={'operationsHits':24,'cliHits':12,'sourceSha256':v.hashlib.sha256(source.encode()).hexdigest(),
            'controlledBoundaries':['filesystem','profile lock/init','execa'],'realWrites':0,'realSubprocesses':0}
  good={'exitCode':0,'counts':{'tests':3,'pass':3,'fail':0,'cancelled':0,'skipped':0,'todo':0},'operations':evidence}
  self.assertTrue(v.accepted_operations(good,source))
  self.assertFalse(v.accepted_operations(good,source+' changed'))
  for name in evidence:
   bad={**good,'operations':{k:x for k,x in evidence.items() if k!=name}}
   self.assertFalse(v.accepted_operations(bad,source))
  self.assertFalse(v.accepted_operations({**good,'counts':{**good['counts'],'skipped':1}},source))
  self.assertFalse(v.accepted_operations({**good,'error':'missing hook evidence'},source))
  fixture=v.OPERATIONS_FIXTURE.read_text(encoding='utf-8')
  self.assertIn('registerHooks',fixture);self.assertIn('await import(cliUrl)',fixture)
  self.assertIn("'ERR_OHOS_PLUGIN_INSTALL_UNAVAILABLE'",fixture)
  self.assertIn("'CONTROLLED_EXECA_BOUNDARY'",fixture)
  self.assertIn('assert.deepEqual(fixed, original, mode)',fixture)
if __name__=='__main__':unittest.main(verbosity=2)
