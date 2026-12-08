"""Pure private-input chat gate checks; no prefix or engine execution."""
from pathlib import Path
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('chat_gate',HERE/'validate-reviewed-companion-chat.py');v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class ChatGateTests(unittest.TestCase):
 def test_actual_supported_node_floor(self):
  for version in ['v24.22.3','v24.22.4','v26.0.0']:self.assertTrue(v.supported_node(version))
  for version in ['v24.21.0','v24.22.2','v22.99.99','not-node']:self.assertFalse(v.supported_node(version))
 def test_freshwork_bidirectional_isolation(self):
  with tempfile.TemporaryDirectory() as temp:
   p=Path(temp);prefix=p/'prefix';prefix.mkdir();self.assertTrue(v.isolated(prefix,p/'fresh',p/'report.json'))
   self.assertFalse(v.isolated(prefix,prefix/'work',p/'report'));self.assertFalse(v.isolated(prefix,p,p/'report'))
   used=p/'used';used.mkdir();self.assertFalse(v.isolated(prefix,used,p/'report'))
 def test_environment_allowlist_excludes_credentials_and_node_injection(self):
  with patch.dict(os.environ,{'AWS_SECRET_ACCESS_KEY':'synthetic','OPENAI_API_KEY':'synthetic','NODE_OPTIONS':'--bad','HTTPS_PROXY':'synthetic','PATH':'bad'}):
   env=v.environment(Path('/prefix'),Path('/work'),Path('/node/bin/node'))
  for key in ['AWS_SECRET_ACCESS_KEY','OPENAI_API_KEY','NODE_OPTIONS','HTTPS_PROXY']:self.assertNotIn(key,env)
  self.assertEqual(env['DSH_PREFIX'],str(Path('/prefix')));self.assertEqual(env['TMP'],str(Path('/work')))
 def test_business_assertions_frozen(self):
  text=v.TEST.read_text(encoding='utf-8')
  self.assertEqual(text.count("test(`real AgentLoop chat receipt"),1)
  for a in ["['success', 'http-error', 'cancel']",'createFixture','agent.followup','agent.cancel',"receipt.usage.start_usage",'snapshot.physicalRequests','receipt.receiptId',"receipt.terminal,'cancelled'"]:
   self.assertIn(a,text)
  self.assertNotIn('guardPreparation =',text);self.assertNotIn('markAgentLoopRequest(',text)
 def test_collect_inputs_binds_common_fixtures_candidates(self):
  evidence=v.load('chat_test_evidence',HERE/'validate-reviewed-llm.py');candidates={key:Path('/synthetic')/(key+'.diff') for key,_ in v.STAGES};node=Path('/node')
  paths=v.collect_inputs(candidates,node,evidence)
  for path in [node,HERE/'validate-reviewed-ui.py',HERE/'validate-reviewed-llm.py',v.TEST,v.REPO/'runtime/tests/fixtures/companion-recall-engine.mjs',*candidates.values()]:self.assertIn(path,paths)
 def test_only_combined_ordinary_scope(self):
  self.assertIn('NOT independently',v.__doc__)
  self.assertEqual([key for key,_ in v.STAGES],['recall','signals','phone','aux','chat'])
 def test_missing_signals_cli_is_rejected(self):
  import contextlib,io
  with tempfile.TemporaryDirectory() as root:
   base=Path(root);argv=[]
   for key in ['prefix','node','report','work-dir','recall-candidate','phone-candidate','aux-candidate','chat-candidate']:
    argv.extend(['--'+key,str(base/key)])
   with self.assertRaises(SystemExit) as caught,contextlib.redirect_stderr(io.StringIO()):v.main(argv)
   self.assertEqual(caught.exception.code,2)
 def test_signals_missing_file_and_hash_drift_fail_binding(self):
  evidence=v.load('signals_evidence',HERE/'validate-reviewed-llm.py')
  with tempfile.TemporaryDirectory() as root:
   candidate=Path(root)/'signals.diff'
   missing=evidence.snapshot_inputs([candidate]);self.assertFalse(evidence.compare_inputs(missing,missing)[0])
   candidate.write_bytes(b'signals-one');before=evidence.snapshot_inputs([candidate])
   candidate.write_bytes(b'signals-two');after=evidence.snapshot_inputs([candidate])
   self.assertFalse(evidence.compare_inputs(before,after)[0])
 def test_signals_original_name_matches_natural_series(self):
  import json
  chain=v.load('signals_walker',HERE/'list-patch-drift.py');rt=chain.load_rtbuild(v.REPO)
  names,_=rt.select_dsh_patches(json.loads((v.REPO/'runtime/patches/pins.json').read_text(encoding='utf-8')),str(v.REPO/'runtime/patches'),'ohos')
  selected=[original for _,original in v.STAGES]
  self.assertEqual([name for name in names if name in selected],selected)
  self.assertEqual(v.STAGES[1][1],'zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz-companion-signals.diff')
if __name__=='__main__':unittest.main(verbosity=2)
