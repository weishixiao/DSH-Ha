"""No-prefix OH MCP gate tests: natural order, exact mutations, input binding."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch
from urllib.parse import unquote
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent

def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
v=load(HERE/'validate-reviewed-ohos-mcp-router.py','reviewed_router')
common=load(HERE/'validate-reviewed-terminal.py','router_common_test')
protocol=load(HERE/'validate-reviewed-tools-protocol.py','router_protocol_test')

# Complete private public-MCP TAP captures; parser regression only, not root acceptance.
CAPTURED_SOURCE_SHA256='8700baefcfea5364e87951b0d6a43257cea2f4a6ed32fcbfd4430613e48c82e9'
CAPTURED_MCP={'unavailable-baseline-mcp-esm': {'exitCode': 1, 'stdout': 'TAP version 13\n# Subtest: OH stdio fails before touching transport or plugin services with stable error\nnot ok 1 - OH stdio fails before touching transport or plugin services with stable error\n  ---\n  duration_ms: 2.3214\n  type: \'test\'\n  location: \'E:\\\\default-workspace\\\\artifacts\\\\tools-protocol-acceptance\\\\ohos-tools\\\\mcp.test.mjs:7:2\'\n  failureType: \'testCodeFailure\'\n  error: |-\n    The validation function is expected to return "true". Received false\n    \n    Caught error:\n    \n    Error: service touched\n  code: \'ERR_ASSERTION\'\n  name: \'AssertionError\'\n  expected: [Function (anonymous)]\n  actual:\n  error: \'service touched\'\n  stack: |-\n    Object.get (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/ohos-tools/mcp.test.mjs:7:157)\n    Module.apply (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/prefix/node_modules/@deepseek-ai/dsh-mcp-client/lib/index.js:2752:6)\n    TestContext.<anonymous> (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/ohos-tools/mcp.test.mjs:7:211)\n    Test.runInAsyncScope (node:async_hooks:226:14)\n    Test.run (node:internal/test_runner/test:1402:25)\n    Test.start (node:internal/test_runner/test:1262:17)\n    startSubtestAfterBootstrap (node:internal/test_runner/harness:387:17)\n    process.processTicksAndRejections (node:internal/process/task_queues:104:5)\n  operator: \'rejects\'\n  stack: |-\n    process.processTicksAndRejections (node:internal/process/task_queues:104:5)\n    async TestContext.<anonymous> (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/ohos-tools/mcp.test.mjs:7:186)\n    async Test.run (node:internal/test_runner/test:1409:7)\n    async startSubtestAfterBootstrap (node:internal/test_runner/harness:387:3)\n  ...\n# Subtest: non-OH stdio preserves real startup path rather than OH refusal\nok 2 - non-OH stdio preserves real startup path rather than OH refusal\n  ---\n  duration_ms: 232.2346\n  type: \'test\'\n  ...\n1..2\n# tests 2\n# suites 0\n# pass 1\n# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 238.0254\n', 'stderr': ''}, 'unavailable-fixed-mcp-esm': {'exitCode': 0, 'stdout': "TAP version 13\n# Subtest: OH stdio fails before touching transport or plugin services with stable error\nok 1 - OH stdio fails before touching transport or plugin services with stable error\n  ---\n  duration_ms: 1.976\n  type: 'test'\n  ...\n# Subtest: non-OH stdio preserves real startup path rather than OH refusal\nok 2 - non-OH stdio preserves real startup path rather than OH refusal\n  ---\n  duration_ms: 233.9737\n  type: 'test'\n  ...\n1..2\n# tests 2\n# suites 0\n# pass 2\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 239.9773\n", 'stderr': ''}, 'unavailable-negative-mcp-esm': {'exitCode': 1, 'stdout': 'TAP version 13\n# Subtest: OH stdio fails before touching transport or plugin services with stable error\nnot ok 1 - OH stdio fails before touching transport or plugin services with stable error\n  ---\n  duration_ms: 2.3016\n  type: \'test\'\n  location: \'E:\\\\default-workspace\\\\artifacts\\\\tools-protocol-acceptance\\\\ohos-tools\\\\mcp.test.mjs:7:2\'\n  failureType: \'testCodeFailure\'\n  error: |-\n    The validation function is expected to return "true". Received false\n    \n    Caught error:\n    \n    Error: service touched\n  code: \'ERR_ASSERTION\'\n  name: \'AssertionError\'\n  expected: [Function (anonymous)]\n  actual:\n  error: \'service touched\'\n  stack: |-\n    Object.get (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/ohos-tools/mcp.test.mjs:7:157)\n    Module.apply (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/prefix/node_modules/@deepseek-ai/dsh-mcp-client/lib/index.js:2755:6)\n    TestContext.<anonymous> (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/ohos-tools/mcp.test.mjs:7:211)\n    Test.runInAsyncScope (node:async_hooks:226:14)\n    Test.run (node:internal/test_runner/test:1402:25)\n    Test.start (node:internal/test_runner/test:1262:17)\n    startSubtestAfterBootstrap (node:internal/test_runner/harness:387:17)\n    process.processTicksAndRejections (node:internal/process/task_queues:104:5)\n  operator: \'rejects\'\n  stack: |-\n    process.processTicksAndRejections (node:internal/process/task_queues:104:5)\n    async TestContext.<anonymous> (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/ohos-tools/mcp.test.mjs:7:186)\n    async Test.run (node:internal/test_runner/test:1409:7)\n    async startSubtestAfterBootstrap (node:internal/test_runner/harness:387:3)\n  ...\n# Subtest: non-OH stdio preserves real startup path rather than OH refusal\nok 2 - non-OH stdio preserves real startup path rather than OH refusal\n  ---\n  duration_ms: 232.8775\n  type: \'test\'\n  ...\n1..2\n# tests 2\n# suites 0\n# pass 1\n# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 238.6747\n', 'stderr': ''}, 'router-baseline-mcp-esm': {'exitCode': 1, 'stdout': "STARTUP_CAUSE undefined\nTAP version 13\n# Subtest: OH public MCP plugin negotiates through pluginProcess spawn and publishes real peer tool\nnot ok 1 - OH public MCP plugin negotiates through pluginProcess spawn and publishes real peer tool\n  ---\n  duration_ms: 135.5322\n  type: 'test'\n  location: 'E:\\\\default-workspace\\\\artifacts\\\\tools-protocol-acceptance\\\\ohos-tools\\\\mcp.test.mjs:10:2'\n  failureType: 'testCodeFailure'\n  error: 'mcp-client(phone): [ERR_OHOS_NO_SPAWN] 鸿蒙本机不支持 stdio MCP 子进程；请改用 streamable-http MCP 服务（本机 HTTP 或远程服务）。'\n  code: 'ERR_OHOS_NO_SPAWN'\n  stack: |-\n    Object.apply [as callback] (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/prefix/node_modules/@deepseek-ai/dsh-mcp-client/lib/index.js:2749:23)\n    Fiber.execute (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/prefix/node_modules/@deepseek-ai/cordis/lib/index.js:388:28)\n    file:///E:/default-workspace/artifacts/tools-protocol-acceptance/prefix/node_modules/@deepseek-ai/cordis/lib/index.js:460:34\n    TestContext.<anonymous> (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/ohos-tools/mcp.test.mjs:10:488)\n    process.processTicksAndRejections (node:internal/process/task_queues:104:5)\n    async Test.run (node:internal/test_runner/test:1409:7)\n    async startSubtestAfterBootstrap (node:internal/test_runner/harness:387:3)\n  ...\n# Subtest: OH without command backend retains stable refusal\nok 2 - OH without command backend retains stable refusal\n  ---\n  duration_ms: 0.4524\n  type: 'test'\n  ...\n1..2\n# tests 2\n# suites 0\n# pass 1\n# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 140.6061\n", 'stderr': ''}, 'router-fixed-mcp-esm': {'exitCode': 0, 'stdout': "TAP version 13\n# Subtest: OH public MCP plugin negotiates through pluginProcess spawn and publishes real peer tool\nok 1 - OH public MCP plugin negotiates through pluginProcess spawn and publishes real peer tool\n  ---\n  duration_ms: 223.1382\n  type: 'test'\n  ...\n# Subtest: OH without command backend retains stable refusal\nok 2 - OH without command backend retains stable refusal\n  ---\n  duration_ms: 0.5177\n  type: 'test'\n  ...\n1..2\n# tests 2\n# suites 0\n# pass 2\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 227.6243\n", 'stderr': ''}, 'router-negative-mcp-esm': {'exitCode': 1, 'stdout': "TAP version 13\n# Subtest: OH public MCP plugin negotiates through pluginProcess spawn and publishes real peer tool\nnot ok 1 - OH public MCP plugin negotiates through pluginProcess spawn and publishes real peer tool\n  ---\n  duration_ms: 220.4686\n  type: 'test'\n  location: 'E:\\\\default-workspace\\\\artifacts\\\\tools-protocol-acceptance\\\\ohos-tools\\\\mcp.test.mjs:10:2'\n  failureType: 'testCodeFailure'\n  error: 'real startup must use pluginProcess spawn'\n  code: 'ERR_ASSERTION'\n  name: 'AssertionError'\n  expected: true\n  actual: false\n  operator: '=='\n  stack: |-\n    TestContext.<anonymous> (file:///E:/default-workspace/artifacts/tools-protocol-acceptance/ohos-tools/mcp.test.mjs:10:620)\n    process.processTicksAndRejections (node:internal/process/task_queues:104:5)\n    async Test.run (node:internal/test_runner/test:1409:7)\n    async startSubtestAfterBootstrap (node:internal/test_runner/harness:387:3)\n  ...\n# Subtest: OH without command backend retains stable refusal\nok 2 - OH without command backend retains stable refusal\n  ---\n  duration_ms: 0.5592\n  type: 'test'\n  ...\n1..2\n# tests 2\n# suites 0\n# pass 1\n# fail 1\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 225.1729\n", 'stderr': ''}, 'router-integration-mcp-esm': {'exitCode': 0, 'stdout': "TAP version 13\n# Subtest: OH public MCP plugin negotiates through pluginProcess spawn and publishes real peer tool\nok 1 - OH public MCP plugin negotiates through pluginProcess spawn and publishes real peer tool\n  ---\n  duration_ms: 221.8465\n  type: 'test'\n  ...\n# Subtest: OH without command backend retains stable refusal\nok 2 - OH without command backend retains stable refusal\n  ---\n  duration_ms: 0.5198\n  type: 'test'\n  ...\n1..2\n# tests 2\n# suites 0\n# pass 2\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 226.1758\n", 'stderr': ''}}

class RouterTests(unittest.TestCase):
 def test_stage_natural_stop_not_later_prerequisite(self):
  chain,rt=Mock(),Mock()
  for case in ('unavailable','router','integration'):
   stop=v.START_CLOSE if case=='integration' else v.MANIFEST[case][0]
   def walk(rt,repo,prefix,target,**kw):
    self.assertEqual(kw['stop_before'],stop);self.assertTrue(kw['strict_ports'])
    kw['overlay_out'].update({v.MCP:'before',v.SDK['esm']:'sdk',v.SDK['cjs']:'sdk'})
    return [{'patch':v.MANIFEST['router'][0],'status':'applies'}] if case=='integration' else []
   chain.walk.side_effect=walk
   token='process.platform === "openharmony" && config.transport === "stdio"' if case=='unavailable' else 'spawn: process.platform === "openharmony" ? ctx.subprocess.pluginProcess.spawn : void 0'
   ports={stop:Path('/candidate')}
   with patch.object(v,'apply_candidate',return_value=({v.MCP:'before'},{v.MCP:token})):arms,rows=v.stage(chain,rt,Path('/prefix'),ports,case)
   self.assertEqual(set(arms),{'fixed'} if case=='integration' else {'baseline','fixed','negative'})
  self.assertEqual(chain.walk.call_count,3)

 def test_missing_natural_router_integration_rejected(self):
  chain=Mock();chain.walk.return_value=[]
  with patch.object(v,'apply_candidate',return_value=({},{})):
   with self.assertRaisesRegex(ValueError,'Natural integration'):v.stage(chain,Mock(),Path('/prefix'),{v.START_CLOSE:Path('/candidate')},'integration')

 def test_registered_failure_propagates(self):
  chain=Mock();chain.walk.side_effect=ValueError('Registered port failed')
  with self.assertRaisesRegex(ValueError,'Registered port failed'):v.stage(chain,Mock(),Path('/prefix'),{},'router')

 def test_complete_target_manifest_required(self):
  rt=Mock()
  for parsed in ([],[(v.MCP,[])],[(v.MCP,[1]),(v.MCP,[2])]):
   rt.parse_unified_diff.return_value=parsed
   with patch.object(Path,'read_text',return_value='patch'):
    with self.assertRaisesRegex(ValueError,'target manifest'):v.apply_candidate(rt,Path('/prefix'),{},Path('/candidate'),{v.MCP})

 def test_negative_all_unique_and_no_other_module_mutated(self):
  rows=[('unavailable-negative',None,v.MCP,'process.platform === "openharmony" && config.transport === "stdio"'),
        ('router-negative',None,v.MCP,'spawn: process.platform === "openharmony" ? ctx.subprocess.pluginProcess.spawn : void 0')]
  for fmt,target in v.SDK.items():
   rows +=[(kind,fmt,target,token) for kind,token in [('callback-negative','if (written && drained) finish();'),('drain-negative','if (written && drained) finish();'),('close-negative','for (const finish of this._pendingSends) finish(error);')]]
  for kind,fmt,target,token in rows:
   source={target:'before '+token+' after','peer.js':'same'};result=v.mutate(source,kind,fmt)
   self.assertEqual(result['peer.js'],'same');self.assertNotEqual(result[target],source[target]);self.assertIn(token,source[target])
   for wrong in ('absent',token+token):
    with self.assertRaisesRegex(ValueError,'exactly once'):v.mutate({target:wrong},kind,fmt)

 def test_input_drift_blocks_even_green_behavior(self):
  before={'files':{'map':'a','node':'b'},'sha256':'x'}
  doc={'validation':{'passed':True},'prefixUnchanged':True,**v.bind_inputs(before,before)};self.assertTrue(v.final_pass(doc))
  for changed in ({'map':'changed','node':'b'},{'map':'a'},{'map':'a','node':'b','new.diff':'x'}):
   doc.update(v.bind_inputs(before,{'files':changed,'sha256':'y'}));self.assertFalse(v.final_pass(doc));self.assertTrue(doc['changedInputs'])

 def test_snapshot_contains_execution_recipe_and_all_candidate_inputs(self):
  with patch.object(Path,'read_bytes',return_value=b'fixture'),patch.object(Path,'rglob',return_value=[]):data=v.input_snapshot(Path.cwd()/'fake-node')
  for path in [*v.FIXTURES.values(),v.HERE/'port-map.txt',v.REPO/'runtime/patches/series',v.REPO/'runtime/patches/pins.json',v.REPO/'runtime/lib/rtbuild.py',v.HERE/'list-patch-drift.py',v.HERE/'validate-reviewed-terminal.py',v.HERE/'validate-reviewed-tools-protocol.py',v.HERE/v.START_CLOSE_CANDIDATE]:self.assertIn(str(path.resolve()),data['files'])

 def test_hook_targets_are_exact_not_cjs_claimed_from_esm(self):
  self.assertEqual(v.required_hooks('router','mcp','esm'),[v.MCP,v.SDK['esm']])
  for fmt in v.SDK:
   self.assertEqual(v.required_hooks('router','sdk',fmt),[v.SDK[fmt]])
   self.assertEqual(v.required_hooks('integration','start-close',fmt),[v.SDK[fmt]])

 def test_immutable_overlay_script_peer_and_format(self):
  p=Path.cwd()/'synthetic prefix';source='await import("node:fs");'
  s=v.script_for(p,{v.MCP:source,v.SDK['cjs']:'module.exports={};'},'router','sdk','cjs')
  line=next(l for l in s.splitlines() if l.startswith('const modules='));modules=json.loads(line[len('const modules='):line.index(';const moduleHookCounts=')])
  self.assertEqual(modules[unquote((p/v.MCP).as_uri()).casefold()]['source'],source)
  self.assertEqual(modules[unquote((p/v.SDK['cjs']).as_uri()).casefold()]['format'],'commonjs')
  self.assertIn('process.env.REVIEWED_OH_MCP_FORMAT="cjs"',s);self.assertIn('process.env.REVIEWED_OH_MCP_PEER=',s)
  self.assertTrue(s.endswith('await import('+json.dumps(v.FIXTURES['sdk'].as_uri())+');\n'))

 def test_exact_counts_failures_and_no_setup_negative(self):
  variants=[('unavailable','mcp',a) for a in ('baseline','fixed','negative')]+[('router','mcp',a) for a in ('baseline','fixed','negative')]+[('router','sdk',a) for a in ('fixed','callback-negative','drain-negative','close-negative')]+[('integration',f,'fixed') for f in ('mcp','sdk','start-close')]
  for case,fixture,arm in variants:
   names=v.expected_failures(case,fixture,arm);total=3 if fixture=='sdk' else 2
   diagnostics={v.REFUSAL:('ERR_ASSERTION','Error: service touched'),v.ROUTED:('ERR_OHOS_NO_SPAWN','ERR_OHOS_NO_SPAWN') if arm=='baseline' else ('ERR_ASSERTION','real startup must use pluginProcess spawn'),v.SEND:('ERR_ASSERTION','send must wait after drain alone' if arm=='callback-negative' else 'send must wait after callback alone'),v.PROCESS_CLOSE:('ERR_ASSERTION','process close must reject pending send'),v.PUBLIC_CLOSE:('ERR_ASSERTION','public close must reject pending send')}
   run={'exitCode':1 if names else 0,'targetHooksPassed':True,'counts':{'tests':total,'pass':total-len(names),'fail':len(names),'skipped':0,'cancelled':0,'todo':0},'failures':{n:{'code':diagnostics[n][0],'diagnostic':diagnostics[n][1]} for n in names}}
   self.assertTrue(v.accepted(run,case,fixture,arm),(case,fixture,arm))
   for delta in ({'targetHooksPassed':False},{'exitCode':None},{'error':'timeout'},{'counts':{**run['counts'],'skipped':1}}):self.assertFalse(v.accepted({**run,**delta},case,fixture,arm))
   if names:self.assertFalse(v.accepted({**run,'failures':{n:{'code':'ERR_TEST_FAILURE','diagnostic':'Cannot find module'} for n in names}},case,fixture,arm))

 def test_actual_helper_parsers_are_used_with_finite_sdk_assertion(self):
  out="TAP version 13\n# Subtest: "+v.PUBLIC_CLOSE+"\nnot ok 1 - "+v.PUBLIC_CLOSE+"\n  ---\n  error: 'public close must reject pending send'\n  code: 'ERR_ASSERTION'\n  name: 'AssertionError'\n  expected: 1\n  actual: 0\n  ...\n1..3\n# tests 3\n# pass 2\n# fail 1\n# skipped 0\n# cancelled 0\n# todo 0\n"
  self.assertEqual(common.tap_counts(out)['fail'],1);parsed=protocol.failures(out);self.assertEqual(set(parsed),{v.PUBLIC_CLOSE});self.assertTrue(v.diagnostic_ok(v.PUBLIC_CLOSE,parsed[v.PUBLIC_CLOSE],'router','close-negative'))

 def test_complete_recorded_real_mcp_tap(self):
  self.assertTrue(CAPTURED_MCP)
  for key,row in CAPTURED_MCP.items():
   case,arm=key.split('-')[:2]
   if arm=='integration':case,arm='integration','fixed'
   parsed={'exitCode':row['exitCode'],'counts':common.tap_counts(row['stdout']),
           'failures':protocol.failures(row['stdout']),'targetHooksPassed':True}
   self.assertTrue(v.accepted(parsed,case,'mcp',arm),key)
   if arm!='fixed':
    parsed['failures']={n:{'code':'ERR_ASSERTION','diagnostic':'unrelated setup failure'} for n in parsed['failures']}
    self.assertFalse(v.accepted(parsed,case,'mcp',arm))

 def test_fixtures_are_real_public_methods_and_finite_controls(self):
  s=v.FIXTURES['sdk'].read_text(encoding='utf-8');self.assertIn("['drain', 'callback']",s);self.assertIn('await turn();',s);self.assertIn('await f.transport.close()',s);self.assertIn('f.child.emit(\'close\', 0)',s)
  m=v.FIXTURES['mcp'].read_text(encoding='utf-8');self.assertIn('fileURLToPath(process.env.REVIEWED_OH_MCP_PEER)',m);self.assertIn('return spawn(program,args,options)',m);self.assertNotIn('test.skip',m)

if __name__=='__main__':unittest.main()
