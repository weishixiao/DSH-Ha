"""Pure runner planning/input boundary tests; these do not execute Linux stages."""
import hashlib,importlib.util,json,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).parent
s=importlib.util.spec_from_file_location('experiment',HERE/'run-alpha2-compose-experiment.py');e=importlib.util.module_from_spec(s);s.loader.exec_module(e)
class ExperimentTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.repo=HERE.resolve().parents[2]
  cls.lock_paths={'dshLockSha256':'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json','processLockSha256':'runtime/ohos/process/package-lock.json'}
  cls.blobs={key:subprocess.check_output(['git','show','HEAD:'+path],cwd=cls.repo) for key,path in cls.lock_paths.items()}
 def lock_tree(self,root):
  for key,path in self.lock_paths.items():
   dest=root/path;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(self.blobs[key])
 def test_linux_dsh_identity_matches_git_blob(self):
  digest=hashlib.sha256(self.blobs['dshLockSha256']).hexdigest()
  self.assertEqual(digest,'aef7b5b4ab6725496de093a6416000b6bbfdc7b7c0eb302ba2ce24510b35c821')
  self.assertEqual(e.experiment_contract(e.reviewed_fixtures(HERE/'fixtures'))['dshLockSha256'],digest)
 def test_linux_process_identity_matches_git_blob(self):
  digest=hashlib.sha256(self.blobs['processLockSha256']).hexdigest()
  self.assertEqual(digest,'5a815fc00cafc62fca834fe3e2abf6792bd3263c1a386cb2948d6a4063ed8f30')
  self.assertEqual(e.experiment_contract(e.reviewed_fixtures(HERE/'fixtures'))['processLockSha256'],digest)
 def test_original_fixture_identities_are_crlf_not_linux(self):
  original=e.reviewed_fixtures(HERE/'fixtures')
  for key,blob in self.blobs.items():
   self.assertNotIn(b'\r',blob)
   self.assertEqual(original[key],hashlib.sha256(blob.replace(b'\n',b'\r\n')).hexdigest())
   self.assertNotEqual(original[key],hashlib.sha256(blob).hexdigest())
 def test_derivation_changes_only_two_locks_and_bin_links(self):
  original=e.reviewed_fixtures(HERE/'fixtures');derived=e.experiment_contract(original)
  expected=json.loads(json.dumps(original));expected['installation']['arguments'].append('--bin-links=false')
  for key,blob in self.blobs.items():expected[key]=hashlib.sha256(blob).hexdigest()
  self.assertEqual(derived,expected)
 def test_exact_linux_blob_pair_passes_runtime_check(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.lock_tree(root)
   e.verify_contract_locks(root,e.experiment_contract(e.reviewed_fixtures(HERE/'fixtures')))
 def assert_lock_rejected(self,key,transform):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.lock_tree(root);(root/self.lock_paths[key]).write_bytes(transform(self.blobs[key]))
   with self.assertRaisesRegex(ValueError,'Contract lock identity differs'):
    e.verify_contract_locks(root,e.experiment_contract(e.reviewed_fixtures(HERE/'fixtures')))
 def test_unknown_dsh_raw_bytes_rejected(self):self.assert_lock_rejected('dshLockSha256',lambda blob:blob+b' ')
 def test_unknown_process_raw_bytes_rejected(self):self.assert_lock_rejected('processLockSha256',lambda blob:blob+b' ')
 def test_crlf_dsh_is_not_accepted_as_linux(self):self.assert_lock_rejected('dshLockSha256',lambda blob:blob.replace(b'\n',b'\r\n'))
 def test_crlf_process_is_not_accepted_as_linux(self):self.assert_lock_rejected('processLockSha256',lambda blob:blob.replace(b'\n',b'\r\n'))
 def test_recipe_report_lists_both_lock_deltas_and_actual_contract_hash(self):
  original=e.reviewed_fixtures(HERE/'fixtures');derived=e.experiment_contract(original)
  with tempfile.TemporaryDirectory() as d:
   contract=Path(d)/'contract.json';e.save(contract,derived);report=e.contract_recipe_change(original,derived,contract)
   self.assertEqual(report['experimentContractSha256'],hashlib.sha256(contract.read_bytes()).hexdigest())
   self.assertEqual(report['reviewedSourceSha256'],'194d4294008124153dac088cd784cdd15bb702b24e26f1cb76beccea8a10741b')
   expected={'installation.arguments.append':'--bin-links=false'}
   for key,blob in self.blobs.items():expected[key]={'before':original[key],'after':hashlib.sha256(blob).hexdigest()}
   self.assertEqual(report['delta'],expected)
 def test_already_declared_bin_links_requires_review(self):
  original=e.reviewed_fixtures(HERE/'fixtures');original['installation']['arguments'].append('--bin-links=true')
  with self.assertRaisesRegex(ValueError,'re-review recipe'):e.experiment_contract(original)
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
