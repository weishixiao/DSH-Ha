"""Pure logic checks for reviewed LLM gates; no runtime prefix or network."""
from pathlib import Path
import importlib.util
import contextlib
import io
import json
import sys
import tempfile
import unittest
from unittest.mock import patch,Mock
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('llm_review',HERE/'validate-reviewed-llm.py');v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
common=v.load('llm_common',HERE/'validate-reviewed-ui.py')
class Gates(unittest.TestCase):
 def test_precise_counts_and_no_skip(self):
  for _,cfg in v.CASES.items():
   n=cfg[3];r={'exitCode':0,'counts':dict(tests=n,**{'pass':n,'fail':0,'cancelled':0,'skipped':0,'todo':0})}
   self.assertTrue(common.accepted(r,n));self.assertFalse(common.accepted({**r,'counts':{**r['counts'],'skipped':1}},n))
 def test_baseline_is_not_arbitrary_failure(self):
  for key in v.CASES:
   self.assertFalse(v.baseline_accepted(common,key,{'exitCode':1,'stdout':'MODULE_NOT_FOUND'}))
  n=1;out="not ok 1 - Bedrock metadata\n  ---\n  error: cacheReadTokens\n  code: ERR_ASSERTION\n  ...\n"
  r={'exitCode':1,'stdout':out,'counts':{'tests':1,'pass':0,'fail':1,'cancelled':0,'skipped':0,'todo':0}}
  self.assertTrue(v.baseline_accepted(common,'bedrock',r))
  self.assertFalse(v.baseline_accepted(common,'bedrock',{**r,'stdout':out+'unhandledRejection'}))
 def test_fixture_real_consumers_and_absence(self):
  for name in ['reviewed-messages-usage.test.mjs','reviewed-piai-usage.test.mjs','reviewed-bedrock-usage.test.mjs']:
   s=(HERE/name).read_text(encoding='utf-8');self.assertIn('BlockAssembler',s);self.assertIn('createUsage',s);self.assertIn('reported',s)
   self.assertNotIn('alpha2-fork-',s)
  s=(HERE/'reviewed-piai-usage.test.mjs').read_text();self.assertIn("['absent usage', null, {}",s);self.assertIn("['explicit zero'",s)
  s=(HERE/'reviewed-bedrock-usage.test.mjs').read_text();self.assertIn("['cache fields absent'",s);self.assertIn('assembler.usage.reported, expected',s)
 def test_empty_original_public_assertions_unchanged(self):
  self.assertEqual((HERE/'reviewed-empty-replay.test.mjs').read_bytes(),(v.REPO/'runtime/tests/empty-tool-name-replay.test.mjs').read_bytes())
 def test_memory_hook_and_no_file_staging(self):
  script=v.memory_script(Path.cwd(),{'node_modules/pkg/lib/index.js':'export{}'},HERE/'reviewed-empty-replay.test.mjs',['node_modules/pkg/lib/index.js'])
  self.assertIn('registerHooks',script);self.assertIn('LOADER_HOOK_MISS',script);self.assertIn("process.platform==='win32'?d.toLowerCase():d",script);self.assertNotIn('writeFile',script)
  self.assertIn('const original=next(url,ctx);const format=original.format;',script)
  self.assertIn('hits[key]===1',script);self.assertIn(v.HOOK_MARKER,script)
 def test_hook_machine_evidence_exact_single_load(self):
  import hashlib
  prefix=Path.cwd();rel='node_modules/pkg/lib/index.js';overlay={rel:'exports.value=1;'};url=(prefix/rel).as_uri();key=v.normalize_url(url)
  evidence={'schema':1,'hits':{key:1},'loaded':[{'url':url,'key':key,'format':'commonjs','sha256':hashlib.sha256(overlay[rel].encode()).hexdigest()}]}
  def run(value):return {'stdout':v.HOOK_MARKER+json.dumps(value)+'\n'}
  self.assertTrue(v.parse_hook_evidence(run(evidence),prefix,overlay,[rel])['passed'])
  for value in [{**evidence,'hits':{key:0}},{**evidence,'hits':{key:2}},
                {**evidence,'loaded':[]},{**evidence,'loaded':evidence['loaded']*2},
                {**evidence,'loaded':[{**evidence['loaded'][0],'sha256':'bad'}]},
                {**evidence,'loaded':[{**evidence['loaded'][0],'format':'json'}]}]:
   self.assertFalse(v.parse_hook_evidence(run(value),prefix,overlay,[rel])['passed'])
  self.assertFalse(v.parse_hook_evidence({'stdout':''},prefix,overlay,[rel])['passed'])
  self.assertFalse(v.parse_hook_evidence({'stdout':run(evidence)['stdout']*2},prefix,overlay,[rel])['passed'])
 def test_inputs_change_or_missing_is_failure(self):
  with tempfile.TemporaryDirectory() as temp:
   p=Path(temp)/'input';p.write_bytes(b'one');before=v.snapshot_inputs([p]);self.assertTrue(v.compare_inputs(before,v.snapshot_inputs([p]))[0])
   p.write_bytes(b'two');self.assertFalse(v.compare_inputs(before,v.snapshot_inputs([p]))[0])
   p.unlink();self.assertFalse(v.compare_inputs(before,v.snapshot_inputs([p]))[0]);self.assertFalse(v.compare_inputs(v.snapshot_inputs([p]),v.snapshot_inputs([p]))[0])
 def test_full_input_binding_includes_node_and_contract_sources(self):
  node=Path.cwd()/'synthetic-node';paths=v.input_paths(node)
  for p in [node,HERE/'validate-reviewed-llm.py',HERE/'validate-reviewed-ui.py',HERE/'list-patch-drift.py',v.REPO/'runtime/lib/rtbuild.py',HERE/'port-map.txt',v.REPO/'runtime/patches/pins.json',v.REPO/'runtime/patches/series']:
   self.assertIn(p,paths)
  for original,candidate,fixture,_ in v.CASES.values():
   self.assertIn(HERE/candidate,paths);self.assertIn(HERE/fixture,paths);self.assertIn(v.REPO/'runtime/patches'/original,paths)
 def test_main_rejects_input_drift_even_if_all_behavior_passes(self):
  with tempfile.TemporaryDirectory() as temp:
   p=Path(temp);prefix=p/'prefix';pkg=prefix/'node_modules/@deepseek-ai/dsh/package.json';pkg.parent.mkdir(parents=True);pkg.write_text('{"version":"0.2.3-alpha.2"}')
   node=p/'node';node.write_bytes(b'before');report=p/'report.json'
   def mutate(*args):
    node.write_bytes(b'after');return [{'passed':True} for _ in range(4)]
   argv=['--prefix',str(prefix),'--node',str(node),'--report',str(report),'--work-dir',str(p/'work')]
   with patch.object(v,'input_paths',return_value={node}),patch.object(v,'validate',side_effect=mutate),contextlib.redirect_stdout(io.StringIO()):self.assertEqual(v.main(argv),1)
   d=json.loads(report.read_text());self.assertFalse(d['passed']);self.assertFalse(d['inputsUnchanged']);self.assertTrue(d['prefixUnchanged']);self.assertEqual(d['changedInputs'],[str(node)])
 def test_exception_reports_nonzero_unchanged(self):
  with tempfile.TemporaryDirectory() as temp:
   p=Path(temp);prefix=p/'prefix';pkg=prefix/'node_modules/@deepseek-ai/dsh/package.json';pkg.parent.mkdir(parents=True);pkg.write_text('{"version":"0.2.3-alpha.2"}')
   node=p/'node';node.touch();report=p/'report.json';argv=['--prefix',str(prefix),'--node',str(node),'--report',str(report),'--work-dir',str(p/'work')]
   with patch.object(v,'validate',side_effect=TimeoutError('test timeout')),contextlib.redirect_stdout(io.StringIO()):self.assertEqual(v.main(argv),1)
   d=json.loads(report.read_text());self.assertTrue(d['prefixUnchanged']);self.assertFalse(d['passed'])
if __name__=='__main__':unittest.main(verbosity=2)
