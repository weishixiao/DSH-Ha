"""PHONE3 gate logic only: no prefix or engine execution."""
from pathlib import Path
import importlib.util
import sys
import tempfile
import unittest
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('phone_gate',HERE/'validate-reviewed-companion-phone.py');v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
common=v.load('phone_common_test',HERE/'validate-reviewed-ui.py')
class PhoneGateTests(unittest.TestCase):
 def test_original_three_contracts_preserved(self):
  original=(v.REPO/'runtime/tests/companion-phone-memory-integration.test.mjs').read_text(encoding='utf-8')
  copied=v.TEST.read_text(encoding='utf-8')
  start=original.index("integration('actual main loop")
  end=original.index("integration('actual Session replay")
  self.assertIn(original[start:end],copied)
  self.assertIn('withRecall: false',copied)
  self.assertNotIn('guardRequest =',copied)
 def test_mutations_unique_and_observational_guard(self):
  source='\n'.join(old for old,new in v.RULES.values())
  arms,bridge=v.mutations(source,v.ABORT_ANCHOR)
  self.assertEqual(arms['fixed'],source)
  self.assertNotEqual(arms['withoutSelection'],source)
  self.assertEqual(arms['withoutPostAuthPhoneGuard'],arms['withoutAbortAndGuard'])
  self.assertEqual(bridge,v.ABORT_REPLACEMENT)
  with self.assertRaises(ValueError):v.mutations(source+source,v.ABORT_ANCHOR)
 def test_exact_negative_names_and_assertions(self):
  for name,numbers in [('withoutSelection',[1,3]),('unmarkedLeaksSelection',[2]),('withoutAbortAndGuard',[3])]:
   out=''
   for n in numbers:
    msg={1:'0 !== 1',2:'A03_PHONE_SELECTED',3:'the retired selected block must not reach fetch after the await 1 !== 0'}[n]
    op='doesNotMatch' if n==2 else 'strictEqual'
    out+='not ok '+str(n)+' - '+v.TITLES[n]+"\n  ---\n  error: "+msg+"\n  code: ERR_ASSERTION\n  name: AssertionError\n  operator: "+op+'\n  ...\n'
   run={'exitCode':1,'stdout':out,'counts':{'tests':3,'pass':3-len(numbers),'fail':len(numbers),'skipped':0,'cancelled':0,'todo':0}}
   self.assertTrue(v.negative_accepted(common,name,run))
   self.assertFalse(v.negative_accepted(common,name,{**run,'stdout':out.replace('ERR_ASSERTION','MODULE_NOT_FOUND')}))
   self.assertFalse(v.negative_accepted(common,name,{**run,'counts':{**run['counts'],'skipped':1}}))
 def test_bridge_machine_negative_evidence(self):
  import hashlib,json
  source='negative source';value={'hits':1,'sha256':hashlib.sha256(source.encode()).hexdigest()}
  run={'stdout':v.NEGATIVE_MARKER+json.dumps(value)+'\n'}
  self.assertTrue(v.bridge_evidence(run,source));self.assertFalse(v.bridge_evidence(run,source+'changed'))
  self.assertFalse(v.bridge_evidence({'stdout':run['stdout']*2},source))
 def test_fixed_three_zero_skip(self):
  run={'exitCode':0,'counts':{'tests':3,'pass':3,'fail':0,'skipped':0,'cancelled':0,'todo':0}}
  self.assertTrue(common.accepted(run,3));self.assertFalse(common.accepted({**run,'exitCode':1},3))
 def test_full_input_binding_includes_locks_mutant_runner_bridge(self):
  gate=v.load('phone_stage_test',HERE/'validate-reviewed-companion-chat.py');node=Path('/node');candidates={key:Path('/input')/(key+'.diff') for key,_ in gate.STAGES}
  paths=v.inputs(candidates,node,gate)
  for p in [node,Path(v.__file__),v.TEST,v.BRIDGE,HERE/'validate-reviewed-companion-chat.py',v.REPO/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json',*candidates.values()]:self.assertIn(p,paths)
if __name__=='__main__':unittest.main(verbosity=2)
