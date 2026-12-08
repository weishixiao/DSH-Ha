"""Agent-model gate logic only; no runtime prefix or network."""
from pathlib import Path
import importlib.util
import sys
import unittest
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('agent_gate',HERE/'validate-reviewed-companion-agent-model.py');v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
common=v.load('agent_common_test',HERE/'validate-reviewed-ui.py')
class AgentModelTests(unittest.TestCase):
 def test_three_cases_and_seven_assembler_branches_frozen(self):
  text=v.TEST.read_text(encoding='utf-8');self.assertEqual(text.count("test('"),3)
  for anchor in ['Object.isFrozen(capability.agent)','Agent capture must not freeze caller-owned input','assert.equal(executed,0)',
   'await handle(f,provider)',"['no finish'","['length finish'","['blank name'","['invalid JSON'","['array JSON'","['duplicate IDs'","['stop with calls'",'INVALID_AGENT_RESPONSE']:
   self.assertIn(anchor,text)
  self.assertNotIn('prepareCompanionAuxiliaryCall =',text)
 def test_exact_baseline_and_clone_negative_failures(self):
  for negative,numbers in [(False,[1,2,3]),(True,[1])]:
   out=''
   for n in numbers:
    out+='not ok '+str(n)+' - '+v.TITLES[n-1]+"\n  ---\n  error: Agent capture must not freeze caller-owned input\n  code: ERR_ASSERTION\n  name: AssertionError\n  ...\n"
   run={'exitCode':1,'stdout':out,'counts':{'tests':3,'pass':3-len(numbers),'fail':len(numbers),'skipped':0,'cancelled':0,'todo':0}}
   self.assertTrue(v.failed_arm(common,run,negative))
   self.assertFalse(v.failed_arm(common,{**run,'stdout':out.replace('ERR_ASSERTION','MODULE_NOT_FOUND')},negative))
   self.assertFalse(v.failed_arm(common,{**run,'counts':{**run['counts'],'skipped':1}},negative))
 def test_fixed_three_zero_skip(self):
  run={'exitCode':0,'counts':{'tests':3,'pass':3,'fail':0,'skipped':0,'cancelled':0,'todo':0}}
  self.assertTrue(common.accepted(run,3));self.assertFalse(common.accepted({**run,'exitCode':1},3))
 def test_input_binding_candidate_lookup_and_helpers(self):
  evidence=v.load('agent_input_test',HERE/'validate-reviewed-llm.py');node=Path('/node');candidate=Path('/candidate.diff');lookup=Path('/lookup.diff')
  paths=v.input_paths(node,candidate,lookup,evidence)
  for p in [node,candidate,lookup,v.TEST,Path(v.__file__),HERE/'validate-reviewed-companion-chat.py',v.REPO/'runtime/patches'/v.ORIGINAL]:self.assertIn(p,paths)
 def test_clone_rule_does_not_replace_assembler(self):
  self.assertIn('structuredClone',v.ANCHOR);self.assertNotIn('structuredClone',v.REPLACEMENT)
  self.assertIn('deepFreeze',v.REPLACEMENT)
 def test_scope_no_screen_or_initiator_claim(self):
  self.assertIn('NOT provider SDK-decoder, screen or phone-initiator proof',v.__doc__)
if __name__=='__main__':unittest.main(verbosity=2)
