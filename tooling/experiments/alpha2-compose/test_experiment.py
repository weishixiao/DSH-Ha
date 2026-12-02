"""Pure runner planning/input boundary tests; these do not execute Linux stages."""
import importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).parent
s=importlib.util.spec_from_file_location('experiment',HERE/'run-alpha2-compose-experiment.py');e=importlib.util.module_from_spec(s);s.loader.exec_module(e)
class ExperimentTests(unittest.TestCase):
 def test_reviewed_fixtures_exact(self):
  c=e.reviewed_fixtures(HERE/'fixtures');self.assertEqual(c['installation']['npmVersion'],'11.20.0')
 def test_changed_fixture_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)
   for name in e.FIXTURES:(p/name).write_bytes((HERE/'fixtures'/name).read_bytes())
   (p/'composition-alpha2.json').write_text('{}')
   with self.assertRaisesRegex(ValueError,'fixture changed'):e.reviewed_fixtures(p)
 def test_no_unsafe_paths(self):
  for value in ('../escape','/absolute'):
   with self.assertRaises(ValueError):e.safe_relative(value)
 def test_map_count_must_be_reviewed103(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);h=r/'runtime/sources/deepseek-harness/patches-alpha2';h.mkdir(parents=True);(h/'port-map.txt').write_text('one.diff=one-alpha2.diff')
   with self.assertRaisesRegex(ValueError,'103'):e.map_candidates(r)
 def test_experiment_recipe_avoids_bin_links_without_mutating_formal(self):
  original=e.reviewed_fixtures(HERE/'fixtures');changed=e.experiment_contract(original)
  self.assertNotIn('--bin-links=false',original['installation']['arguments']);self.assertEqual(changed['installation']['arguments'][-1],'--bin-links=false')
  text=(HERE/'run-alpha2-compose-experiment.py').read_text()
  self.assertIn("self.npm_install('pristine-npm-ci',pristine,lock,config['installation']['arguments'])",text)
  self.assertIn('save(contract,config)',text);self.assertIn("'--contract',contract",text)
  self.assertNotIn('remove_npm_shims',text);self.assertNotIn('tree_digest',text)
 def test_local_link_lock_nodes_are_not_hidden_by_bin_flag(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'lock.json'
   for entry in ({'resolved':'file:../local'},{'link':True,'resolved':'../local'}):
    p.write_text(json.dumps({'packages':{'node_modules/fixture':entry}}))
    with self.assertRaisesRegex(ValueError,'local/link'):e.registry_lock_only(p)
   p.write_text(json.dumps({'packages':{'node_modules/fixture':{'resolved':'https://registry.npmjs.org/fixture/-/fixture.tgz'}}}));self.assertIn('packages',e.registry_lock_only(p))
 def test_actual_apis_and_order_no_fabricated_receipt(self):
  text=(HERE/'run-alpha2-compose-experiment.py').read_text()
  for value in ('record-office-retirement-candidate.py','prepare-inputs.py','--keep-expanded','compose-alpha2.py','final-ios-import-audit','--patches-dir','--patch-pins'):
   self.assertIn(value,text)
  self.assertLess(text.index("'shared-compose'"),text.index("'ios-review-specialize'"));self.assertLess(text.index("'ios-review-audit'"),text.index("self.current='ios-review-inputs'"))
  self.assertNotIn("save(prepared/'prepared-inputs.json'",text);self.assertNotIn('continue-on-error',text)
 def test_ios_missing_input_is_distinct_pending_not_success(self):
  text=(HERE/'run-alpha2-compose-experiment.py').read_text();self.assertIn('except ReviewPending as error',text);self.assertIn('code=3',text);self.assertIn('save(empty,[])',text);self.assertNotIn('exceptions.append',text)
  self.assertIn('self.a.ios_omissions_sha is None',text)
 def test_workflow_is_manual_readonly_and_failure_visible(self):
  text=(HERE.resolve().parents[2]/'.github/workflows/alpha2-compose-experiment.yml').read_text();self.assertIn('workflow_dispatch:',text);self.assertIn('contents: read',text);self.assertIn("node-version: '24.22.3'",text);self.assertIn('npm@11.20.0',text);self.assertIn('if: always()',text)
  for value in ('secrets.','contents: write','continue-on-error','gh release','git push'):self.assertNotIn(value,text)
 def test_root_identity_saved_on_pending_and_failure(self):
  text=(HERE/'run-alpha2-compose-experiment.py').read_text();self.assertIn("save(e.work/'source-identity-after.json'",text);self.assertIn("'rootUnchanged':after==e.source_before",text)
if __name__=='__main__':unittest.main()
