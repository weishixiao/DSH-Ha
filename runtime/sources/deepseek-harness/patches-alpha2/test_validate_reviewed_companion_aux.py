"""AUX3 logic checks only; no prefix/network/native engine execution."""
from pathlib import Path
import importlib.util
import sys
import unittest
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('aux_gate',HERE/'validate-reviewed-companion-aux.py');v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
class AuxTests(unittest.TestCase):
 def test_exact_append_only_visibility_no_business_rewrite(self):
  source='var RequestFiles = class { retry() { return true; } };\nexport {other};'
  exposed=v.visibility(source);self.assertEqual(exposed,source+v.APPEND);self.assertEqual(exposed[:-len(v.APPEND)],source)
  for bad in ['no real binding',source+source,exposed]:
   with self.assertRaises(ValueError):v.visibility(bad)
 def test_three_cases_keep_real_spies_and_positive_control(self):
  source=v.TEST.read_text(encoding='utf-8');self.assertEqual(source.count("test('"),3)
  for anchor in ['prepareExtensions(){extensions++;throw Error(',"assert.equal(extensions,0)",
    "typeof deepseek.RequestFiles.prototype.retry",'return original.apply(this,args)',
    "error.code==='INVALID_REQUEST'",'assert.equal(retries,0',"assert(retries>=1",'assert.equal(ordinaryPost,2)',
    "fileId:++uploads===1?'file-old':'file-new'",'await entered.promise','assert.equal(fetchSignal.aborted,false)',
    'controller.abort(',"result.error.code,'ABORTED'",'agent.followup','await agent.whenIdle()']:
   self.assertIn(anchor,source)
  self.assertNotIn('assert.ok(true)',source);self.assertNotIn('if (deepseek.RequestFiles)',source)
 def test_inputs_include_locks_five_candidates_and_helpers(self):
  gate=v.load('aux_stage_test',HERE/'validate-reviewed-companion-chat.py');evidence=v.load('aux_input_test',HERE/'validate-reviewed-llm.py')
  node=Path('/node');candidates={key:Path('/inputs')/(key+'.diff') for key,_ in gate.STAGES}
  paths=v.inputs(candidates,node,gate,evidence)
  for path in [node,v.TEST,Path(v.__file__),HERE/'validate-reviewed-companion-chat.py',HERE/'validate-reviewed-ui.py',HERE/'validate-reviewed-llm.py',v.REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json',*candidates.values()]:self.assertIn(path,paths)
 def test_exact_three_zero_skip_and_no_setup_pass(self):
  common=v.load('aux_count_test',HERE/'validate-reviewed-ui.py')
  run={'exitCode':0,'counts':{'tests':3,'pass':3,'fail':0,'cancelled':0,'skipped':0,'todo':0}}
  self.assertTrue(common.accepted(run,3));self.assertFalse(common.accepted({**run,'exitCode':1},3))
  self.assertFalse(common.accepted({**run,'counts':{**run['counts'],'skipped':1}},3))
  self.assertFalse(common.accepted({'exitCode':None,'error':'test timeout'},3))
 def test_scope_is_limited(self):
  self.assertIn('remaining AUX contracts remain pending',v.__doc__)
if __name__=='__main__':unittest.main(verbosity=2)
