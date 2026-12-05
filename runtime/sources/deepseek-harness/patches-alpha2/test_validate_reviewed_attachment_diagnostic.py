"""Pure finite-gate oracle tests; no prefix/SDK/persistence execution."""
from pathlib import Path
import copy,importlib.util,json,unittest
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('diagnostic_gate',HERE/'validate-reviewed-attachment-diagnostic.py');g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
def sample(arm):
 lines=['# tests 9','# pass 9','# fail 0','# skipped 0','# cancelled 0','# todo 0','# DIAGNOSTIC_HOOK {"hits":1,"codecHits":1}']
 for damage,(code,message)in g.KNOWN.items():
  direct={'layer':'direct','damage':damage,'code':code,'message':message,'name':'LlmError'if arm=='fixed'else'AttachmentError'}
  if arm=='fixed':direct['causeName']='AttachmentError'
  lines.extend('# '+json.dumps(f,ensure_ascii=True)for f in [direct,{'damage':damage,'requests':0,'failed':{'data':{'reason':{'error':{'code':code,'message':message}}}}},{'damage':damage,'requestCount':1,'recovered':{'data':{'reason':{'kind':'completed'}}}}])
 return {'exitCode':0,'stdout':'\n'.join(lines)+'\n','stderr':''}
class GateOracle(unittest.TestCase):
 def test_both_arms_nine_green_public_equal_direct_different(self):
  before=g.inspect(sample('before'),'before');fixed=g.inspect(sample('fixed'),'fixed');self.assertEqual(before['publicKnown'],fixed['publicKnown']);self.assertNotEqual(before['directType'],fixed['directType'])
 def test_skip_duplicate_count_and_exit_fail_closed(self):
  for old,new in [('# skipped 0','# skipped 1'),('# tests 9','# tests 8'),('# pass 9','# pass 9\n# pass 9')]:
   r=sample('fixed');r['stdout']=r['stdout'].replace(old,new)
   with self.assertRaises(ValueError):g.inspect(r,'fixed')
  r=sample('fixed');r['exitCode']=1
  with self.assertRaises(ValueError):g.inspect(r,'fixed')
 def test_both_real_module_hooks_required(self):
  for replacement in ['{"hits":0,"codecHits":1}','{"hits":1,"codecHits":0}']:
   r=sample('fixed');r['stdout']=r['stdout'].replace('{"hits":1,"codecHits":1}',replacement)
   with self.assertRaisesRegex(ValueError,'hooks'):g.inspect(r,'fixed')
 def test_type_cause_not_flattened_to_public_equivalence(self):
  with self.assertRaisesRegex(ValueError,'Direct wrapper'):g.inspect(sample('before'),'fixed')
  r=sample('fixed');r['stdout']=r['stdout'].replace('"causeName": "AttachmentError"','"causeName": "Error"')
  with self.assertRaisesRegex(ValueError,'cause'):g.inspect(r,'fixed')
 def test_message_and_code_exact_including_chinese(self):
  for old,new in [('Attachment object is missing.','storage path leaked'),('ATTACHMENT_CORRUPT','UNKNOWN'),('\\u9e3f','\\ufffd')]:
   r=sample('fixed');self.assertIn(old,r['stdout']);r['stdout']=r['stdout'].replace(old,new)
   with self.assertRaises(ValueError):g.inspect(r,'fixed')
 def test_no_image_post_and_exact_text_recovery(self):
  for old,new in [('"requests": 0','"requests": 1'),('"requestCount": 1','"requestCount": 2'),('"kind": "completed"','"kind": "error"')]:
   r=sample('fixed');r['stdout']=r['stdout'].replace(old,new)
   with self.assertRaises(ValueError):g.inspect(r,'fixed')
if __name__=='__main__':unittest.main(verbosity=2)
