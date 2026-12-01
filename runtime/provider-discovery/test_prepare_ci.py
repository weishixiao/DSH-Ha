import hashlib,importlib.util,io,json,pathlib,tarfile,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[2]

def load(file,name):
 s=importlib.util.spec_from_file_location(name,ROOT/'runtime/provider-discovery'/file);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
prepare=load('prepare-ci.py','prepare');consumer=load('validate-ci.py','consumer')
class PortabilityTests(unittest.TestCase):
 def test_assemble_full_parts_and_detect_mutation(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d);(p/'one').write_bytes(b'a');(p/'two').write_bytes(b'b')
   m={'sha256':prepare.sha(b'ab'),'parts':[{'file':f,'size':1,'sha256':prepare.sha(v)} for f,v in [('one',b'a'),('two',b'b')]]}
   self.assertEqual(prepare.assemble_archive(p,m),b'ab');(p/'two').write_bytes(b'x')
   with self.assertRaises(ValueError):prepare.assemble_archive(p,m)
 def test_tar_escape_and_links_rejected(self):
  for name,link in [('../../escape',False),('link',True)]:
   stream=io.BytesIO()
   with tarfile.open(fileobj=stream,mode='w:gz') as t:
    i=tarfile.TarInfo('./packages/'+name)
    if link:i.type=tarfile.SYMTYPE;i.linkname='/tmp/other';t.addfile(i)
    else:i.size=1;t.addfile(i,io.BytesIO(b'x'))
   with tempfile.TemporaryDirectory() as d:
    with self.assertRaises(ValueError):prepare.extract_source(stream.getvalue(),pathlib.Path(d))
 def test_receipt_relpaths_hash_and_no_escape(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);(root/'file').write_bytes(b'bytes');(root/'generation').mkdir();(root/'source').mkdir();(root/'tools').mkdir()
   data={'schema':2,'passed':True,'prefixUnchanged':True,'generatorRecipeUnchanged':True,
    'generatorRecipeInputs':{},'generatorRecipeInputsAfter':{},'executablesBefore':{'nodeSha256':'x'},'executablesAfter':{'nodeSha256':'x'},
    'files':{'file':consumer.sha(b'bytes')},'paths':{'generationWork':'generation','generationSource':'source','generationTools':'tools'},'outputs':{}}
   for label in ('repro-a','repro-b'):
    out=root/label/'out';out.mkdir(parents=True);data['outputs'][label]={}
    for name in prepare.GENERATED:
     (out/name).write_bytes(b'generated');digest=consumer.sha(b'generated');data['outputs'][label][name]=digest;data['files'][label+'/out/'+name]=digest
   receipt=root/'generation-receipt.json';receipt.write_text(json.dumps(data));self.assertEqual(consumer.verified_receipt(receipt)[1]['generationWork'],root/'generation')
   b_output=root/'repro-b/out/typert.host.js';b_output.write_bytes(b'mutated')
   with self.assertRaises(ValueError):consumer.verified_receipt(receipt)
   b_output.write_bytes(b'generated');data['files'].pop('repro-b/out/typert.host.js');receipt.write_text(json.dumps(data))
   with self.assertRaisesRegex(ValueError,'Actual output missing'):consumer.verified_receipt(receipt)
   data['files']['repro-b/out/typert.host.js']=consumer.sha(b'generated');receipt.write_text(json.dumps(data))
   (root/'file').write_bytes(b'changed')
   with self.assertRaises(ValueError):consumer.verified_receipt(receipt)
   data['files']={};data['paths']['generationSource']='../outside';receipt.write_text(json.dumps(data))
   with self.assertRaises((ValueError,FileNotFoundError)):consumer.verified_receipt(receipt)
 def test_prefix_binding_cannot_pair_receipt_with_another_prefix(self):
  from unittest.mock import Mock
  common=Mock();common.fingerprint.return_value=('A',{})
  self.assertTrue(consumer.prefix_binding(common,pathlib.Path('/synthetic'),{'prefixAfterSha256':'A'})['matched'])
  with self.assertRaisesRegex(ValueError,'differs from generating prefix'):consumer.prefix_binding(common,pathlib.Path('/synthetic'),{'prefixAfterSha256':'B'})
 def test_recipe_snapshot_detects_mutation(self):
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d);(p/'tools').mkdir();(p/'prepare-ci.py').write_text('before')
   for name in ('package.json','package-lock.json'):(p/'tools'/name).write_text('{}')
   with patch.object(prepare,'HERE',p):
    before=prepare.recipe_snapshot();(p/'prepare-ci.py').write_text('after');self.assertNotEqual(before,prepare.recipe_snapshot())
 def test_repository_keys_are_portable(self):
  source=(ROOT/'runtime/provider-discovery/prepare-ci.py').read_text(encoding='utf-8')
  self.assertIn('p.relative_to(repo).as_posix():sha(p.read_bytes())',source)
 def test_recovered_receipt_never_formal(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'generation-receipt.json';p.write_text(json.dumps({'schema':2,'passed':True,'recovered':True}))
   with self.assertRaisesRegex(ValueError,'Recovered diagnostic'):consumer.verified_receipt(p)
 def test_tools_exact_contract(self):
  pkg=json.loads((ROOT/'runtime/provider-discovery/tools/package.json').read_text(encoding='utf-8'));self.assertEqual(pkg['dependencies'],prepare.TOOLS)
  self.assertEqual(prepare.sha((ROOT/'runtime/provider-discovery/tools/package-lock.json').read_bytes()),'d5dae6417c25b9a6bb58c6fed2979f7932f77998d58141b306e5395a6c376771')
 def test_generators_full_identity_single_build(self):
  for name in ('generate-host-remote.mjs','generate-browser.mjs'):
   text=(ROOT/'runtime/provider-discovery'/name).read_text(encoding='utf-8')
   self.assertNotIn('slice(0, 16)',text)
   for digest in prepare.PATCHED.values():self.assertIn(digest,text)
  browser=(ROOT/'runtime/provider-discovery/generate-browser.mjs').read_text(encoding='utf-8');self.assertEqual(browser.count('await build('),1)
if __name__=='__main__':unittest.main()
