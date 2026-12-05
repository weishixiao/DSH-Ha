#!/usr/bin/env python3
"""Pure codec-error gate tests; no runtime prefix execution."""
import importlib.util,json,os
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.dont_write_bytecode=True
s=importlib.util.spec_from_file_location('codec',Path(__file__).with_name('validate-reviewed-ohos-image-codec-errors.py'));v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
class CodecErrorsTests(unittest.TestCase):
 def record(self):return{'exitCode':0,'targetHookHits':1,'counts':{'tests':5,'pass':5,'fail':0,'cancelled':0,'skipped':0,'todo':0}}
 def test_five_exact_actual_errors_not_native_success(self):
  good=self.record();self.assertTrue(v.accepted(good))
  for key in good['counts']:self.assertFalse(v.accepted({**good,'counts':{**good['counts'],key:good['counts'][key]+1}}))
  for key,value in[('targetHookHits',0),('error','missing module'),('exitCode',1)]:self.assertFalse(v.accepted({**good,key:value}))
 def test_seven_explicit_identity_sources(self):
  self.assertEqual(len(v.SOURCES),7);self.assertEqual(len(v.RESPONSIBILITIES),14)
  self.assertEqual(v.SOURCES[2][1],'companion-phone-memory-request.diff')
  self.assertTrue(any(r[0]=='atomic-publication'for r in v.SOURCES))
 def test_original_responsibility_manifest_not_behavior_oracle(self):
  source='\n'.join(token for _,token in v.RESPONSIBILITIES)
  self.assertEqual(len(v.responsibility_manifest(source)),14)
  with self.assertRaises(ValueError):v.responsibility_manifest('missing all hooks')
 def test_fixture_real_public_methods_and_private_paths(self):
  source=v.FIXTURE.read_text(encoding='utf-8');self.assertEqual(source.count("test('"),5)
  for token in['m.readRequestImageFile','m.createRequestImage','m.LocalAttachmentStore','store.readImageRequest','ATTACHMENT_NOT_FOUND','ATTACHMENT_CORRUPT','AbortSignal.abort(reason)']:self.assertIn(token,source)
  self.assertIn('REVIEWED_CODEC_WORK',source);self.assertNotIn('E:/',source)
  self.assertNotIn("globalThis[Symbol.for('dsh.go.ohos.image-codec')]=",source)
 def test_source_visibility_and_actual_target_hook(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);(p/'package.json').write_text('{"type":"module"}')
   script=v.script_for(p,{v.TARGET:'export const actual=1;','node_modules/dep.js':'export const predecessor=1;'},p/'work')
   for token in['actual=1','predecessor=1','createRequestImage','hits!==1','CODEC_CORDIS_URL']:self.assertIn(token,script)
 def test_real_tap_and_hook_parse(self):
  good=self.record();output='\n'.join('# %s %s'%row for row in good['counts'].items())+'\n# REVIEWED_CODEC_HOOK {"targetHookHits":1}\n';run=v.subprocess.CompletedProcess(['node'],0,output,'')
  with patch.object(v.subprocess,'run',return_value=run):self.assertTrue(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1)))
  run.stdout+='# REVIEWED_CODEC_HOOK {}\n'
  with patch.object(v.subprocess,'run',return_value=run):self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1)))
 def test_clean_env_absolute_timeout(self):
  with patch.dict(os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil'},clear=True):self.assertNotIn('API_KEY',v.environment(Path.cwd()));self.assertNotIn('NODE_OPTIONS',v.environment(Path.cwd()))
  with self.assertRaises(Exception):v.absolute('relative')
  with patch.object(v.subprocess,'run',side_effect=v.subprocess.TimeoutExpired(['node'],1)):self.assertFalse(v.accepted(v.execute(Path('/node'),'',Path.cwd(),1)))
if __name__=='__main__':unittest.main(verbosity=2)
