"""No-prefix tests: natural source staging, exact failures and safe test seams."""
import importlib.util,json
from pathlib import Path
import sys,unittest
from unittest.mock import Mock,patch
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent

def load(p,n):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
v=load(HERE/'validate-reviewed-workspace-sandbox.py','sandbox_gate')

class SandboxTests(unittest.TestCase):
 def test_natural_stage_complete_and_unique_write_mutation(self):
  chain,rt=Mock(),Mock()
  def walk(rt,repo,prefix,target,**kw):
   self.assertEqual(kw['stop_before'],v.ORIGINAL);self.assertTrue(kw['strict_ports']);kw['overlay_out'].update({v.LOCAL:'local before',v.SANDBOX:'sandbox before'});return []
  chain.walk.side_effect=walk;rt.parse_unified_diff.return_value=[(v.LOCAL,[1]),(v.SANDBOX,[2])]
  source='\tasync writeText(){return ohosWorkspaceEdit?.workspaceEditScope(fresh, policy, signal);}\n\tasync editText(){keep();}'
  rt.apply_hunks.side_effect=['local fixed',source]
  with patch.object(Path,'read_text',return_value='patch'):arms,_=v.stage(chain,rt,Path('/prefix'),{},Path('/candidate'))
  self.assertEqual(chain.walk.call_count,1);self.assertEqual(arms['fixed'][v.LOCAL],arms['negative'][v.LOCAL]);self.assertIn('return void 0',arms['negative'][v.SANDBOX]);self.assertIn('keep();',arms['negative'][v.SANDBOX])
 def test_registered_failure_fatal(self):
  chain=Mock();chain.walk.side_effect=ValueError('Registered port failed')
  with self.assertRaisesRegex(ValueError,'Registered port failed'):v.stage(chain,Mock(),Path('/prefix'),{},Path('/candidate'))
 def test_target_manifest_not_partial(self):
  chain,rt=Mock(),Mock();chain.walk.return_value=[];rt.parse_unified_diff.return_value=[(v.LOCAL,[1])]
  with patch.object(Path,'read_text',return_value='patch'):
   with self.assertRaisesRegex(ValueError,'two-target'):v.stage(chain,rt,Path('/prefix'),{},Path('/candidate'))
 def test_exact_negative_scope_failure_not_enoent_or_setup(self):
  for arm in ('fixed','negative'):
   rows={} if arm=='fixed' else {v.POSITIVE:{'code':'ERR_ASSERTION','diagnostic':'write creates one scope\n0 !== 1'}}
   run={'exitCode':0 if arm=='fixed' else 1,'hooksPassed':True,'counts':{'tests':2,'pass':2 if arm=='fixed' else 1,'fail':0 if arm=='fixed' else 1,'skipped':0,'cancelled':0,'todo':0},'failures':rows}
   self.assertTrue(v.accepted(run,arm))
   for change in ({'hooksPassed':False},{'exitCode':None},{'error':'setup'},{'counts':{**run['counts'],'skipped':1}}):self.assertFalse(v.accepted({**run,**change},arm))
   if arm=='negative':
    for error in ('ENOENT missing','FS_NOT_FOUND','Cannot find module'):
     self.assertFalse(v.accepted({**run,'failures':{v.POSITIVE:{'code':'ERR_TEST_FAILURE','diagnostic':error}}},arm))
 def test_descriptor_restoration_is_finally_and_original_binding_retained(self):
  text=v.TEST.read_text(encoding='utf-8')
  self.assertIn("Object.getOwnPropertyDescriptor(process, 'platform')",text)
  self.assertIn('Object.getOwnPropertyDescriptor(globalThis, symbol)',text)
  begin=text.index('try {');end=text.index('function io()')
  block=text[begin:end]
  self.assertIn('} finally {',block);self.assertIn("Object.defineProperty(process, 'platform', platformDescriptor)",block)
  self.assertIn('if (seamDescriptor) Object.defineProperty(globalThis, symbol, seamDescriptor)',block)
  self.assertIn('else delete globalThis[symbol]',block)
 def test_negative_ordinary_write_is_absolute_present_and_cleanup_private(self):
  text=v.TEST.read_text(encoding='utf-8')
  self.assertIn("mkdtemp(join(work, 'sandbox-'))",text)
  self.assertIn("await writeFile(path, 'alpha\\r\\n')",text)
  self.assertIn("internals.platform = 'linux'",text)
  self.assertIn("await f.readActual(), 'beta\\r\\n', 'negative ordinary publication completed'",text)
  self.assertIn('await rm(root, { recursive: true, force: true })',text)
  self.assertNotIn("targetKey:'controlled/",text)
 def test_full_memory_sources_hooks_and_work_path(self):
  p=Path.cwd()/'prefix';work=Path.cwd()/'private';script=v.script_for(p,{v.LOCAL:'local',v.SANDBOX:'sandbox'},work)
  self.assertIn('counts[key]=(counts[key]||0)+1',script);self.assertIn('process.env.REVIEWED_SANDBOX_WORK='+json.dumps(str(work)),script)
  self.assertIn('"source": "sandbox"',script)
 def test_input_drift_blocks_success(self):
  before={'files':{'candidate':'a'},'sha256':'a'};doc={'prefixUnchanged':True,'validation':{'passed':True},**v.bind(before,before)};self.assertTrue(v.final_pass(doc))
  doc.update(v.bind(before,{'files':{'candidate':'changed'},'sha256':'b'}));self.assertFalse(v.final_pass(doc))
 def test_input_manifest_contains_both_helpers_and_explicit_candidate(self):
  node=Path.cwd()/'node';candidate=Path.cwd()/'candidate'
  with patch.object(Path,'read_bytes',return_value=b'bytes'),patch.object(Path,'rglob',return_value=[]):files=v.snapshot(node,candidate)['files']
  for p in (node,candidate,v.TEST,HERE/'list-patch-drift.py',HERE/'validate-reviewed-terminal.py',HERE/'validate-reviewed-tools-protocol.py',v.REPO/'runtime/patches/series',v.REPO/'runtime/patches/pins.json'):
   self.assertIn(str(p.resolve()),files)
if __name__=='__main__':unittest.main()
