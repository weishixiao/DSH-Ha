"""AUX6 logic checks only; no prefix/network/native engine execution."""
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
 def test_six_cases_keep_real_spies_and_positive_control(self):
  source=v.TEST.read_text(encoding='utf-8');self.assertEqual(source.count("test('"),6)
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
 def test_exact_six_zero_skip_and_no_setup_pass(self):
  common=v.load('aux_count_test',HERE/'validate-reviewed-ui.py')
  run={'exitCode':0,'counts':{'tests':6,'pass':6,'fail':0,'cancelled':0,'skipped':0,'todo':0}}
  self.assertTrue(common.accepted(run,6));self.assertFalse(common.accepted({**run,'exitCode':1},6))
  self.assertFalse(common.accepted({**run,'counts':{**run['counts'],'skipped':1}},6))
  self.assertFalse(common.accepted({'exitCode':None,'error':'test timeout'},6))
 def test_scope_is_limited(self):
  self.assertIn('remaining AUX contracts remain pending',v.__doc__)
  self.assertIn('Session isolation pending',v.__doc__)
 def test_new_boundaries_use_real_dependencies_and_exact_errors(self):
  source=v.TEST.read_text(encoding='utf-8')
  for anchor in ["resolveAuth(){calls++;throw sentinel;}","error===sentinel", "error.code==='MISSING_CREDENTIAL'",'registration.replace([provider])',
                 "result.error.code,'COMPANION_AUXILIARY_STALE'",'await entered.promise',"assert.equal(authCalls,1)",
                 "controller.abort(reason)","error===reason&&error.code==='ABORTED'","assert.equal(authCalls,0)"]:
   self.assertIn(anchor,source)
  self.assertNotIn('adapters.set(',source)
 def test_boundary_controls_require_unique_actual_anchors(self):
  source='\n'.join(rule[0] for rule in v.CONTROL_RULES.values())
  arms=v.controls(source);self.assertEqual(arms['fixed'],source)
  for name in v.CONTROL_RULES:self.assertNotEqual(arms[name],source)
  with self.assertRaises(ValueError):v.controls(source+source)
 def test_precise_boundary_failure_not_arbitrary_setup_error(self):
  common=v.load('aux_negative_test',HERE/'validate-reviewed-ui.py')
  for name,number,title,message in [
   ('withoutRegistrationIdentity',5,'registration changed during actual auth await rejects stale before fetch','Expected values to be strictly equal'),
   ('withoutPreStreamGuard',6,'abort after prepare but before stream preserves exact reason and performs no auth or fetch','Missing expected exception')]:
   output='not ok '+str(number)+' - '+title+"\n  ---\n  error: "+message+"\n  code: ERR_ASSERTION\n  name: AssertionError\n  ...\n"
   run={'exitCode':1,'stdout':output,'counts':{'tests':6,'pass':5,'fail':1,'skipped':0,'cancelled':0,'todo':0}}
   self.assertTrue(v.negative_accepted(common,name,run))
   self.assertFalse(v.negative_accepted(common,name,{**run,'stdout':output.replace('ERR_ASSERTION','MODULE_NOT_FOUND')}))
   self.assertFalse(v.negative_accepted(common,name,{**run,'counts':{**run['counts'],'skipped':1}}))
if __name__=='__main__':unittest.main(verbosity=2)
