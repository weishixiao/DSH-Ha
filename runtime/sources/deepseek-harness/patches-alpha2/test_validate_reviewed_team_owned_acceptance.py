"""Pure gate oracle checks only; no native persistence or prefix execution."""
from pathlib import Path
import importlib.util,unittest
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('team_owned_gate',HERE/'validate-reviewed-team-owned-acceptance.py');g=importlib.util.module_from_spec(s);s.loader.exec_module(g)
def sample(negative=False):
 lines=['TAP version 13']
 for i,name in enumerate(g.NAMES,1):
  failed=negative and i<=2;lines.append(('not ok 'if failed else'ok ')+str(i)+' - '+name)
  if failed:lines.extend(['  ---','  code: ERR_ASSERTION','  ...'])
 lines.extend(['# tests 7','# pass '+('5'if negative else'7'),'# fail '+('2'if negative else'0'),'# skipped 0','# cancelled 0','# todo 0','# TEAM_TARGET_HITS 1'])
 return {'exitCode':1 if negative else 0,'stdout':'\n'.join(lines)+'\n','stderr':''}
class Oracle(unittest.TestCase):
 def test_fixed_and_target_negative(self):
  self.assertTrue(g.inspect(sample(),'fixed')['passed']);self.assertEqual(g.inspect(sample(True),'withoutInitialFlush')['failedTests'],g.NAMES[:2])
 def test_skip_count_duplicate_and_exit_rejected(self):
  for old,new in [('# skipped 0','# skipped 1'),('# tests 7','# tests 6'),('# pass 7','# pass 7\n# pass 7')]:
   r=sample();r['stdout']=r['stdout'].replace(old,new)
   with self.assertRaises(ValueError):g.inspect(r,'fixed')
  r=sample();r['exitCode']=1
  with self.assertRaises(ValueError):g.inspect(r,'fixed')
 def test_target_hook_exact(self):
  for old,new in [('# TEAM_TARGET_HITS 1','# TEAM_TARGET_HITS 0'),('# TEAM_TARGET_HITS 1','# TEAM_TARGET_HITS 1\n# TEAM_TARGET_HITS 1')]:
   r=sample();r['stdout']=r['stdout'].replace(old,new)
   with self.assertRaisesRegex(ValueError,'hook'):g.inspect(r,'fixed')
 def test_negative_wrong_test_or_typeerror_not_green(self):
  r=sample(True);r['stdout']=r['stdout'].replace('not ok 1 -','ok 1 -').replace('ok 3 -','not ok 3 -')
  with self.assertRaises(ValueError):g.inspect(r,'withoutInitialFlush')
  r=sample(True);r['stdout']+='TypeError: missing peer\n'
  with self.assertRaisesRegex(ValueError,'environment'):g.inspect(r,'withoutInitialFlush')
 def test_mutation_unique_and_visibility_append_only(self):
  text='before\n'+g.FLUSH+'\nafter';self.assertNotIn(g.FLUSH,g.without_initial_flush(text))
  for wrong in ['',text+text]:
   with self.assertRaises(ValueError):g.without_initial_flush(wrong)
  self.assertTrue(g.EXPORTS.startswith('\nexport {'));self.assertNotIn('function ',g.EXPORTS)
 def test_unexpected_stderr_and_renamed_test_rejected(self):
  r=sample();r['stderr']='unexpected warning'
  with self.assertRaises(ValueError):g.inspect(r,'fixed')
  r=sample();r['stdout']=r['stdout'].replace(g.NAMES[0],'unrelated success')
  with self.assertRaises(ValueError):g.inspect(r,'fixed')
if __name__=='__main__':unittest.main(verbosity=2)
