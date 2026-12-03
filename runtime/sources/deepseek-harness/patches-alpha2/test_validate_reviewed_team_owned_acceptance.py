"""Pure gate oracle checks only; no native persistence or prefix execution."""
from pathlib import Path
import importlib.util,unittest
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('team_owned_gate',HERE/'validate-reviewed-team-owned-acceptance.py');g=importlib.util.module_from_spec(s);s.loader.exec_module(g)
def sample(arm='fixed'):
 failures=[] if arm=='fixed' else g.NAMES[:2] if arm=='withoutInitialFlush' else g.NAMES[-1:]
 lines=['TAP version 13']
 for i,name in enumerate(g.NAMES,1):
  failed=name in failures;lines.append(('not ok 'if failed else'ok ')+str(i)+' - '+name)
  if failed:lines.extend(['  ---','  code: ERR_ASSERTION','  ...'])
 lines.extend(['# tests 9','# pass '+str(9-len(failures)),'# fail '+str(len(failures)),'# skipped 0','# cancelled 0','# todo 0','# TEAM_TARGET_HITS 1'])
 return {'exitCode':1 if failures else 0,'stdout':'\n'.join(lines)+'\n','stderr':''}
class Oracle(unittest.TestCase):
 def test_fixed_and_target_negative(self):
  self.assertTrue(g.inspect(sample(),'fixed')['passed']);self.assertEqual(g.inspect(sample('withoutInitialFlush'),'withoutInitialFlush')['failedTests'],g.NAMES[:2])
 def test_historical_negative_has_exact_single_failure(self):
  result=g.inspect(sample('withoutHistoricalAcceptance'),'withoutHistoricalAcceptance')
  self.assertTrue(result['passed']);self.assertEqual(result['failedTests'],g.NAMES[-1:]);self.assertEqual(result['counts'],{'tests':9,'pass':8,'fail':1,'skipped':0,'cancelled':0,'todo':0})
 def test_skip_count_duplicate_and_exit_rejected(self):
  for arm in ['fixed','withoutInitialFlush','withoutHistoricalAcceptance']:
   for old,new in [('# skipped 0','# skipped 1'),('# tests 9','# tests 8'),('# pass ','# pass 0\n# pass ')]:
    r=sample(arm);r['stdout']=r['stdout'].replace(old,new)
    with self.assertRaises(ValueError):g.inspect(r,arm)
   r=sample(arm);r['exitCode']=0 if r['exitCode'] else 1
   with self.assertRaises(ValueError):g.inspect(r,arm)
 def test_old_seven_case_sample_rejected(self):
  for arm in ['fixed','withoutInitialFlush','withoutHistoricalAcceptance']:
   failures=g.NAMES[:2] if arm=='withoutInitialFlush' else []
   lines=['TAP version 13']
   for i,name in enumerate(g.NAMES[:7],1):
    lines.append(('not ok 'if name in failures else'ok ')+str(i)+' - '+name)
    if name in failures:lines.extend(['  ---','  code: ERR_ASSERTION','  ...'])
   lines.extend(['# tests 7','# pass '+str(7-len(failures)),'# fail '+str(len(failures)),'# skipped 0','# cancelled 0','# todo 0','# TEAM_TARGET_HITS 1'])
   r={'exitCode':1 if failures else 0,'stdout':'\n'.join(lines)+'\n','stderr':''}
   with self.assertRaises(ValueError):g.inspect(r,arm)
 def test_target_hook_exact(self):
  for arm in ['fixed','withoutInitialFlush','withoutHistoricalAcceptance']:
   for old,new in [('# TEAM_TARGET_HITS 1','# TEAM_TARGET_HITS 0'),('# TEAM_TARGET_HITS 1','# TEAM_TARGET_HITS 1\n# TEAM_TARGET_HITS 1')]:
    r=sample(arm);r['stdout']=r['stdout'].replace(old,new)
    with self.assertRaisesRegex(ValueError,'hook'):g.inspect(r,arm)
 def test_negative_wrong_test_or_typeerror_not_green(self):
  for arm in ['withoutInitialFlush','withoutHistoricalAcceptance']:
   r=sample(arm)
   if arm=='withoutInitialFlush':r['stdout']=r['stdout'].replace('not ok 1 -','ok 1 -').replace('ok 3 -','not ok 3 -')
   else:r['stdout']=r['stdout'].replace('not ok 9 -','ok 9 -').replace('ok 8 -','not ok 8 -')
   with self.assertRaisesRegex(ValueError,'expected independent'):g.inspect(r,arm)
   for error in ['TypeError: missing peer','SyntaxError: broken source']:
    r=sample(arm);r['stdout']+=error+'\n'
    with self.assertRaisesRegex(ValueError,'environment'):g.inspect(r,arm)
   r=sample(arm);r['stdout']=r['stdout'].replace('ERR_ASSERTION','NOT_RESUMABLE')
   with self.assertRaisesRegex(ValueError,'environment'):g.inspect(r,arm)
 def test_mutation_unique_and_visibility_append_only(self):
  text='before\n'+g.FLUSH+'\nafter';self.assertNotIn(g.FLUSH,g.without_initial_flush(text))
  for wrong in ['',text+text]:
   with self.assertRaises(ValueError):g.without_initial_flush(wrong)
  gate='if (!historicallyOwnedMessageAccepted(source.events, source.inheritedEventCount,'
  self.assertIn('if (!ownedMessageAccepted(source.events, source.inheritedEventCount,',g.without_historical_acceptance(gate))
  for wrong in ['',gate+gate]:
   with self.assertRaises(ValueError):g.without_historical_acceptance(wrong)
  self.assertTrue(g.EXPORTS.startswith('\nexport {'));self.assertNotIn('function ',g.EXPORTS)
 def test_unexpected_stderr_and_renamed_test_rejected(self):
  for arm in ['fixed','withoutInitialFlush','withoutHistoricalAcceptance']:
   r=sample(arm);r['stderr']='unexpected warning'
   with self.assertRaises(ValueError):g.inspect(r,arm)
   r=sample(arm);r['stdout']=r['stdout'].replace(g.NAMES[0],'unrelated success')
   with self.assertRaises(ValueError):g.inspect(r,arm)
if __name__=='__main__':unittest.main(verbosity=2)
