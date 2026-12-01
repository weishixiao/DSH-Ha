"""No-prefix provider gate tests. Never generates or opens exclusive input."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent

def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
v=load(HERE/'validate-reviewed-provider-discovery.py','provider_gate')

class ProviderTests(unittest.TestCase):
 def test_nine_targets_include_all_changed_declarations(self):
  self.assertEqual(len(v.targets()),9)
  self.assertIn('node_modules/@deepseek-ai/dsh-llm/lib/typert.remote-client.d.ts',v.targets())
  self.assertNotIn('node_modules/@deepseek-ai/dsh-llm/lib/typert.host.d.ts',v.targets())
  self.assertEqual(len(v.BASE_FAILURES),9)

 def test_strict_once_same_snapshot(self):
  chain,rt=Mock(),Mock()
  def walk(rt,repo,prefix,target,**kw):
   self.assertEqual(kw['stop_before'],v.ORIGINAL);self.assertTrue(kw['strict_ports']);kw['overlay_out'].update({r:'before' for r in v.targets()});return []
  chain.walk.side_effect=walk;rt.parse_unified_diff.return_value=[(r,['h']) for r in v.targets()];rt.apply_hunks.return_value='after'
  with patch.object(Path,'read_text',return_value='patch'):arms,_=v.stage(chain,rt,Path('/prefix'),{})
  self.assertEqual(chain.walk.call_count,1);self.assertEqual(len(arms['fixed']),9)
  self.assertTrue(all(s=='before' for s in arms['baseline'].values()));self.assertTrue(all(s=='after' for s in arms['fixed'].values()))

 def test_missing_declaration_or_duplicate_targets_rejected(self):
  chain,rt=Mock(),Mock();chain.walk.return_value=[]
  for parsed in ([(r,[1]) for r in v.targets() if not r.endswith('typert.remote-client.d.ts')],[(v.BROWSER,[1])]*9):
   rt.parse_unified_diff.return_value=parsed
   with patch.object(Path,'read_text',return_value='patch'):
    with self.assertRaisesRegex(ValueError,'nine provider targets'):v.stage(chain,rt,Path('/prefix'),{})

 def test_registered_failure_propagates(self):
  chain=Mock();chain.walk.side_effect=ValueError('Registered port failed')
  with self.assertRaisesRegex(ValueError,'Registered port failed'):v.stage(chain,Mock(),Path('/prefix'),{})

 def test_browser_exact_staged_text_not_fs_hook(self):
  prefix=Path.cwd()/'synthetic prefix';browser='window.__ModuleLoader__.load({factory:()=>({})});'
  script=v.script_for(prefix,{v.BROWSER:browser,'peer.cjs':'module.exports={};'})
  self.assertIn('globalThis.__REVIEWED_PROVIDER_BROWSER__='+json.dumps(browser),script)
  self.assertIn('moduleHookCounts[key]=(moduleHookCounts[key]||0)+1',script)
  self.assertTrue(script.endswith('await import('+json.dumps(v.FIXTURE.as_uri())+');\n'))
  self.assertNotIn('readFileSync',script)

 def test_original_twelve_business_assertions_preserved(self):
  original=(v.REPO/'runtime/tests/provider-discovery-headers.test.mjs').read_text(encoding='utf-8')
  fixture=v.FIXTURE.read_text(encoding='utf-8')
  expected=original.replace("import { readFileSync } from 'node:fs';", "import { createHash } from 'node:crypto';")
  expected=expected.replace("runInNewContext(readFileSync(join(base, 'dsh-api-remotes/lib/client.js'), 'utf8'), {", "assert.equal(typeof globalThis.__REVIEWED_PROVIDER_BROWSER__, 'string');\n  console.log('# PROVIDER_BROWSER_SHA256 ' + createHash('sha256').update(globalThis.__REVIEWED_PROVIDER_BROWSER__).digest('hex'));\n  runInNewContext(globalThis.__REVIEWED_PROVIDER_BROWSER__, {")
  self.assertEqual(fixture.replace('\r\n','\n'),expected.replace('\r\n','\n'))
  self.assertNotIn('readFileSync',fixture)

 def test_fixed_and_baseline_exact_names_counts_zero_skip(self):
  for arm in ('baseline','fixed'):
   names=v.BASE_FAILURES if arm=='baseline' else set()
   run={'exitCode':1 if names else 0,'hooksPassed':True,'browserSourcePassed':True,
    'counts':{'tests':12,'pass':12-len(names),'fail':len(names),'skipped':0,'cancelled':0,'todo':0},
    'failures':{n:{'code':'ERR_ASSERTION','diagnostic':'header assertion'} for n in names}}
   self.assertTrue(v.accepted(run,arm))
   for delta in ({'exitCode':None},{'hooksPassed':False},{'browserSourcePassed':False},{'error':'timeout'},{'counts':{**run['counts'],'skipped':1}}):self.assertFalse(v.accepted({**run,**delta},arm))
   if names:self.assertFalse(v.accepted({**run,'failures':{n:{'code':'ERR_TEST_FAILURE','diagnostic':'Cannot find module'} for n in names}},arm))

 def test_generated_dts_identity_is_not_just_substring(self):
  prefix=Path('/prefix');fixed={r:'bad' for r in v.targets()}
  with self.assertRaisesRegex(ValueError,'Generated identity mismatch'):v.declaration_identity(prefix,fixed)

 def test_snapshot_binds_generation_and_recipe(self):
  root=Path.cwd();work=root/'generation';source=root/'source';tools=root/'tools'
  with patch.object(Path,'read_bytes',return_value=b'fixture'),patch.object(Path,'is_file',return_value=True),patch.object(Path,'rglob',return_value=[]),patch.object(Path,'glob',return_value=[]):data=v.snapshot(root/'node',work,source,tools)
  for p in (work/'GEN-EVIDENCE.json',work/'gen-browser.mjs',work/'gen-host-remote.mjs',work/'generation-real-stdout.txt',tools/'package-lock.json',HERE/'port-map.txt',v.REPO/'runtime/patches/series',v.REPO/'runtime/patches/pins.json'):
   self.assertIn(str(p.resolve()),data['files'])
  for r in v.PATCHED_TS:self.assertIn(str((source/r).resolve()),data['files'])

 def test_actual_common_parser_retains_header_failure_names(self):
  common=load(HERE/'validate-reviewed-terminal.py','provider_test_common');protocol=load(HERE/'validate-reviewed-tools-protocol.py','provider_test_protocol')
  out="TAP version 13\n# Subtest: Host and remote client normal and strict codecs carry draft headers\nnot ok 1 - Host and remote client normal and strict codecs carry draft headers\n  ---\n  code: 'ERR_ASSERTION'\n  name: 'AssertionError'\n  error: 'headers missing'\n  ...\n1..12\n# tests 12\n# pass 3\n# fail 9\n# skipped 0\n# cancelled 0\n# todo 0\n"
  self.assertEqual(common.tap_counts(out)['tests'],12);self.assertEqual(set(protocol.failures(out)),{'Host and remote client normal and strict codecs carry draft headers'})

if __name__=='__main__':unittest.main()
