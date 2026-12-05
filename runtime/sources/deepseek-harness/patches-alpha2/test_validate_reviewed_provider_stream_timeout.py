#!/usr/bin/env python3
"""Pure two-SDK gate logic; no runtime prefix execution."""
import importlib.util,json,os
from pathlib import Path
import sys,unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
s=importlib.util.spec_from_file_location('provider',Path(__file__).with_name('validate-reviewed-provider-stream-timeout.py'));v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class ProviderTests(unittest.TestCase):
 def record(self,suite,fixed):
  total=9 if suite=='direct'else 8;fails=0 if fixed else (2 if suite=='direct'else 4)
  return {'exitCode':int(fails>0),'targetHookHits':[1,1],'counts':{'tests':total,'pass':total-fails,'fail':fails,'cancelled':0,'skipped':0,'todo':0},'failedTests':[]if fixed else v.failure_names(suite),'exchanges':[{'sdk':sdk,'mode':mode,'requests':1,'onResponses':1}for sdk in ['openai-responses.js','anthropic-messages.js']for mode in ['idle','reset','late-body','abort']]}
 def test_exact_counts_failure_names_hooks_and_real_exchanges(self):
  for suite in ['direct','loopback']:
   for fixed in [False,True]:
    good=self.record(suite,fixed);self.assertTrue(v.accepted(good,suite,fixed))
    for key in good['counts']:
     self.assertFalse(v.accepted({**good,'counts':{**good['counts'],key:good['counts'][key]+1}},suite,fixed))
    self.assertFalse(v.accepted({**good,'targetHookHits':[1,0]},suite,fixed))
    self.assertFalse(v.accepted({**good,'failedTests':['other failure']},suite,fixed))
    self.assertFalse(v.accepted({**good,'error':'timeout'},suite,fixed))
  for bad in [[],self.record('loopback',True)['exchanges'][:-1]]:
   self.assertFalse(v.exchanges_valid({'exchanges':bad}))
  records=self.record('loopback',True)['exchanges'];records[0]['requests']=2;self.assertFalse(v.exchanges_valid({'exchanges':records}))
 def test_inverse_targets_restore_exact_baseline_and_require_unique_match(self):
  self.assertEqual(v.inverse('aFIXb',[('old','FIX')]),'aoldb')
  for bad in ['absent','FIXFIX']:
   with self.assertRaises(ValueError):v.inverse(bad,[('old','FIX')])
 def test_original_direct_and_new_loopback_contract(self):
  original=v.DIRECT.read_text(encoding='utf-8');fixture=v.LOOPBACK.read_text(encoding='utf-8')
  self.assertIn("'openai-completions.js'",original)
  self.assertIn("['idle','reset','late-body','abort']",fixture)
  self.assertEqual(len(v.TARGETS),2)
  self.assertIn('maxRetries:0',fixture);self.assertIn('onResponses',fixture);self.assertIn('await dispatcher.destroy()',fixture)
 def test_full_overlay_dual_actual_sdk_hooks(self):
  source=v.script_for(Path.cwd(),{v.TARGETS[0]:'export const first=1;',v.TARGETS[1]:'export const second=1;','node_modules/dep.js':'export const predecessor=1;'},v.LOOPBACK)
  for text in ['first=1','second=1','predecessor=1','hits.some(n=>n!==1)']:self.assertIn(text,source)
 def test_tap_and_exchange_evidence_parse(self):
  rec=self.record('loopback',True);output='\n'.join('# %s %s'%row for row in rec['counts'].items())+'\n# REVIEWED_PROVIDER_HOOK {"targetHookHits":[1,1]}\n'
  output+=''.join('# # REVIEWED_PROVIDER_EXCHANGE '+json.dumps(row)+'\n'for row in rec['exchanges'])
  run=v.subprocess.CompletedProcess(['node'],0,output,'')
  with patch.object(v.subprocess,'run',return_value=run):result=v.execute(Path('/node'),'',Path.cwd(),1)
  self.assertTrue(v.accepted(result,'loopback',True))
 def test_environment_and_timeout_absolute(self):
  with patch.dict(os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil','DSH_PREFIX':'evil'},clear=True):
   env=v.environment(Path.cwd());self.assertNotIn('API_KEY',env);self.assertNotIn('NODE_OPTIONS',env);self.assertEqual(env['TMP'],str(Path.cwd()))
  with self.assertRaises(Exception):v.absolute('relative')
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):
   self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1),'direct',False))
if __name__=='__main__':unittest.main(verbosity=2)
