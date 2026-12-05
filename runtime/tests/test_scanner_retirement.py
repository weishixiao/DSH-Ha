"""Private pure/in-memory scanner/consumer tests; never real prefix execution."""
import contextlib,copy,hashlib,importlib.util,io,json
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import Mock,patch
sys.dont_write_bytecode=True
REPO=Path(__file__).resolve().parents[2]
BASE=REPO
def load(p,n):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
v=load(BASE/'runtime/sources/deepseek-harness/patches-alpha2/list-patch-drift.py','scanner_proposal')
real=load(REPO/'runtime/lib/rtbuild.py','real_parser')
consumer=load(REPO/'runtime/lib/engine_retirement_consumer.py','real_consumer')

def digest(path):return hashlib.sha256(b''.join(p.read_bytes() for p in sorted(path.rglob('*')) if p.is_file())).hexdigest()

class ScannerTests(unittest.TestCase):
 def setup(self,d,names):
  root=Path(d)/'repo';prefix=Path(d)/'prefix';prefix.mkdir();(prefix/'file').write_text('old\n');(root/'runtime/patches').mkdir(parents=True);(root/'runtime/lib').mkdir();(root/'runtime/locks/dsh-0.2.3-alpha.2').mkdir(parents=True)
  (root/'runtime/patches/pins.json').write_text('{}');(root/'runtime/locks/dsh-0.2.3-alpha.2/package.json').write_text('{"dependencies":{"@deepseek-ai/dsh":"0.2.3-alpha.2"}}')
  (root/'runtime/lib/engine_source.py').write_text("import hashlib\ndef tree_digest(prefix):\n return hashlib.sha256(b''.join(p.read_bytes() for p in sorted(prefix.rglob('*')) if p.is_file())).hexdigest()\n")
  for name in names:(root/'runtime/patches'/name).write_text('--- a/file\n+++ b/file\n@@ -1 +1 @@\n-old\n+new\n')
  rt=Mock();rt.select_dsh_patches.return_value=(names,names);rt.parse_unified_diff.side_effect=real.parse_unified_diff;rt.apply_hunks.side_effect=real.apply_hunks
  return root,prefix,rt
 def binding(self,prefix,consumed,pending):return {'schema':1,'registrySha256':'a'*64,'identity':{'prefixTreeSha256':digest(prefix)},'consumed':consumed,'pending':pending}
 def test_default_has_no_consumer_and_same_rows(self):
  with tempfile.TemporaryDirectory() as d:
   root,prefix,rt=self.setup(d,['apply.diff']);out={};rows=v.walk(rt,root,prefix,'ohos',overlay_out=out)
   self.assertEqual(rows,[{'patch':'apply.diff','status':'applies'}]);rt.retirement_selection.assert_not_called();self.assertEqual(out,{'file':'new\n'});self.assertEqual((prefix/'file').read_text(),'old\n')
 def test_verified_rows_count_without_deleting_series_pending_stays_blocked(self):
  names=['one.diff','two.diff','office.diff','team.diff','apply.diff']
  with tempfile.TemporaryDirectory() as d:
   root,prefix,rt=self.setup(d,names);(root/'runtime/patches/team.diff').write_text('--- a/absent\n+++ b/absent\n@@ -1 +1 @@\n-old\n+new\n')
   binding=self.binding(prefix,names[:3],['team.diff']);rt.retirement_selection.return_value=(names[3:],binding)
   rows=v.walk(rt,root,prefix,'ohos',retirement_registry=Path('/registry'),retirement_prefix=Path('/pristine'))
   self.assertEqual(len(rows),5);self.assertEqual([r['status'] for r in rows],['verified-retired']*3+['blocked','applies']);self.assertEqual(rt.retirement_selection.call_count,2);self.assertEqual((prefix/'file').read_text(),'old\n')
 def test_registered_verified_port_not_skipped(self):
  with tempfile.TemporaryDirectory() as d:
   root,prefix,rt=self.setup(d,['registered.diff']);rt.retirement_selection.return_value=([],self.binding(prefix,['registered.diff'],[]))
   with self.assertRaisesRegex(ValueError,'Registered ports must not be retired'):v.walk(rt,root,prefix,'ohos',ports={'registered.diff':Path('/candidate')},strict_ports=True,retirement_registry=Path('/registry'),retirement_prefix=Path('/pristine'))
 def test_registered_failure_still_fatal_in_retirement_mode(self):
  with tempfile.TemporaryDirectory() as d:
   root,prefix,rt=self.setup(d,['registered.diff']);rt.retirement_selection.return_value=(['registered.diff'],self.binding(prefix,[],[]));candidate=root/'candidate.diff';candidate.write_text('--- a/missing\n+++ b/missing\n@@ -1 +1 @@\n-old\n+new\n')
   with self.assertRaisesRegex(ValueError,'Registered port failed'):v.walk(rt,root,prefix,'ohos',ports={'registered.diff':candidate},strict_ports=True,retirement_registry=Path('/registry'),retirement_prefix=Path('/pristine'))
 def test_stale_registry_rejected_before_any_patch_parse(self):
  with tempfile.TemporaryDirectory() as d:
   root,prefix,rt=self.setup(d,['apply.diff']);rt.retirement_selection.side_effect=ValueError('Retirement identity differs')
   with self.assertRaisesRegex(ValueError,'identity differs'):v.walk(rt,root,prefix,'ohos',retirement_registry=Path('/registry'),retirement_prefix=Path('/pristine'))
   rt.parse_unified_diff.assert_not_called()
 def test_patched_application_input_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root,prefix,rt=self.setup(d,['apply.diff']);binding=self.binding(prefix,[],[]);(prefix/'file').write_text('already patched')
   rt.retirement_selection.return_value=(['apply.diff'],binding)
   with self.assertRaisesRegex(ValueError,'exact evidenced pristine'):v.walk(rt,root,prefix,'ohos',retirement_registry=Path('/registry'),retirement_prefix=Path('/pristine'))
   rt.parse_unified_diff.assert_not_called()
 def test_midscan_registry_change_rejected_before_overlay_return(self):
  with tempfile.TemporaryDirectory() as d:
   root,prefix,rt=self.setup(d,['apply.diff']);binding=self.binding(prefix,[],[]);changed={**binding,'registrySha256':'b'*64};rt.retirement_selection.side_effect=[(['apply.diff'],binding),(['apply.diff'],changed)];out={}
   with self.assertRaisesRegex(ValueError,'changed during scan'):v.walk(rt,root,prefix,'ohos',overlay_out=out,retirement_registry=Path('/registry'),retirement_prefix=Path('/pristine'))
   self.assertEqual(out,{})
 def test_real_consumer_pending_cannot_omit(self):
  doc={'identity':{},'retirements':[{'patch':'office','status':'upstream-satisfied'},{'patch':'team','status':'pending-manual-review'}]};verified={'office':{'verified':True},'team':{'verified':False}}
  retained,binding=consumer.select(['office','team','other'],doc,verified,'a'*64);self.assertEqual(retained,['team','other']);self.assertEqual(binding['pending'],['team'])
  with self.assertRaisesRegex(ValueError,'remain declared'):consumer.select(['office','other'],doc,verified,'a'*64)
 def test_real_consumer_unverified_cannot_retire(self):
  doc={'identity':{},'retirements':[{'patch':'office','status':'upstream-satisfied'}]}
  with self.assertRaisesRegex(ValueError,'Unverified'):consumer.select(['office'],doc,{'office':{'verified':False}},'a'*64)
 def test_paired_option_validation_delegated_to_real_consumer(self):
  for registry,pristine in ((Path('/registry'),None),(None,Path('/pristine'))):
   with self.assertRaisesRegex(ValueError,'supplied together'):consumer.consume([], '0.2.3-alpha.2',registry,pristine,REPO)
 def test_stop_retired_patch_preserves_natural_boundary(self):
  with tempfile.TemporaryDirectory() as d:
   root,prefix,rt=self.setup(d,['retired.diff','apply.diff']);rt.retirement_selection.return_value=(['apply.diff'],self.binding(prefix,['retired.diff'],[]));out={}
   self.assertEqual(v.walk(rt,root,prefix,'ohos',stop_before='retired.diff',overlay_out=out,retirement_registry=Path('/registry'),retirement_prefix=Path('/pristine')),[]);self.assertEqual(out,{})

 def test_main_default_summary_exact_compatibility(self):
  with tempfile.TemporaryDirectory() as d:
   root,prefix,rt=self.setup(d,['apply.diff'])
   with patch.object(sys,'argv',['scanner','--repo',str(root),'--prefix',str(prefix)]),patch.object(v,'load_rtbuild',return_value=rt),contextlib.redirect_stdout(io.StringIO()) as output:
    self.assertEqual(v.main(),0)
   self.assertEqual(output.getvalue(),'{"applies": 1, "blocked": 0, "patches": 1}\n')
 def test_main_explicit_total266_classification(self):
  with tempfile.TemporaryDirectory() as d:
   root,prefix,rt=self.setup(d,['apply.diff']);rows=[{'patch':str(i),'status':'applies'} for i in range(261)]+[{'patch':'retired'+str(i),'status':'verified-retired'} for i in range(3)]+[{'patch':n,'status':'blocked','file':'absent','reason':'pending'} for n in ('team','attachment')]
   with patch.object(sys,'argv',['scanner','--repo',str(root),'--prefix',str(prefix),'--retirement-registry',str(root/'registry'),'--retirement-prefix',str(prefix)]),patch.object(v,'load_rtbuild',return_value=rt),patch.object(v,'walk',return_value=rows),contextlib.redirect_stdout(io.StringIO()) as output,contextlib.redirect_stderr(io.StringIO()):
    self.assertEqual(v.main(),1)
   self.assertEqual(json.loads(output.getvalue()),{'applies':261,'blocked':2,'patches':266,'total':266,'verified-retired':3})

if __name__=='__main__':unittest.main()
