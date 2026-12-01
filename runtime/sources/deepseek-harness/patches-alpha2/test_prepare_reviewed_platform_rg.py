#!/usr/bin/env python3
"""Pure and small-tar RG preparation tests; never copy a runtime prefix."""
import base64,hashlib,importlib.util,io,json
from pathlib import Path
import tarfile,tempfile,unittest
from unittest.mock import patch
s=importlib.util.spec_from_file_location('rgprep',Path(__file__).with_name('prepare-reviewed-platform-rg.py'));v=importlib.util.module_from_spec(s);s.loader.exec_module(v)
def archive(rows):
 out=io.BytesIO()
 with tarfile.open(fileobj=out,mode='w:gz')as t:
  for name,data,kind in rows:
   info=tarfile.TarInfo(name);info.type=kind;info.size=len(data)if kind==tarfile.REGTYPE else 0;t.addfile(info,io.BytesIO(data)if info.size else None)
 return out.getvalue()
class RGPrepareTests(unittest.TestCase):
 def test_integrity_and_exact_package(self):
  data=archive([('package/package.json',b'{"name":"@vscode/ripgrep-win32-x64","version":"1.18.0"}',tarfile.REGTYPE),('package/bin/rg.exe',b'fixture executable',tarfile.REGTYPE)])
  integrity='sha512-'+base64.b64encode(hashlib.sha512(data).digest()).decode();v.verify(data,integrity)
  self.assertEqual(v.checked_package(data,'@vscode/ripgrep-win32-x64','1.18.0')['bin/rg.exe'],b'fixture executable')
  with self.assertRaises(ValueError):v.verify(data+b'x',integrity)
  with self.assertRaises(ValueError):v.checked_package(data,'wrong','1.18.0')
 def test_tar_paths_links_duplicates_rejected(self):
  for name in['/absolute','package/../escape','package/a/../../escape','package/C:/escape','package/a\\b']:
   with self.assertRaises(ValueError):v.members(archive([(name,b'x',tarfile.REGTYPE)]))
  for kind in[tarfile.SYMTYPE,tarfile.LNKTYPE,tarfile.CHRTYPE]:
   with self.assertRaises(ValueError):v.members(archive([('package/link',b'',kind)]))
  with self.assertRaises(ValueError):v.members(archive([('package/x',b'a',tarfile.REGTYPE),('package/x',b'b',tarfile.REGTYPE)]))
 def test_platform_lock_exact_optional_os_cpu(self):
  lock=json.loads((Path(__file__).resolve().parents[4]/'runtime/locks/dsh-0.2.3-alpha.2/package-lock.json').read_text())
  name,wrapper,row=v.select(lock,'win32','x64');self.assertEqual(name,'@vscode/ripgrep-win32-x64');self.assertEqual(row['version'],'1.18.0')
  with self.assertRaises(ValueError):v.select(lock,'unknown','x64')
  row['cpu']=['arm64']
  with self.assertRaises(ValueError):v.select(lock,'win32','x64')
 def test_new_out_and_no_overlap(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);source=p/'source';source.mkdir();lock=p/'lock';node=p/'node';lock.touch();node.touch()
   v.paths_valid(source,p/'out',lock,node,p/'cache',p/'report')
   for out,cache,report in[(source/'out',p/'cache',p/'report'),(p/'out',source/'cache',p/'report'),(p/'out',p/'cache',source/'report')]:
    with self.assertRaises(ValueError):v.paths_valid(source,out,lock,node,cache,report)
   (p/'out').mkdir()
   with self.assertRaises(ValueError):v.paths_valid(source,p/'out',lock,node,p/'cache',p/'report')
 def test_existing_wrapper_verified_not_reinstalled(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root)/'package';files={'package.json':b'{}','lib/index.js':b'export const rgPath=1;'}
   self.assertTrue(v.install_files(p,files));self.assertFalse(v.install_files(p,files))
   (p/'lib/index.js').write_bytes(b'changed')
   with self.assertRaises(ValueError):v.install_files(p,files)
 def test_offline_cache_still_integrity_checked(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);data=b'archive';integrity='sha512-'+base64.b64encode(hashlib.sha512(data).digest()).decode();row={'integrity':integrity,'resolved':'https://registry.npmjs.org/example.tgz'}
   with self.assertRaises(ValueError):v.archive(row,p,True)
   cache=p/(hashlib.sha256(integrity.encode()).hexdigest()+'.tgz');cache.write_bytes(data);self.assertEqual(v.archive(row,p,True),data)
   cache.write_bytes(b'corrupt')
   with self.assertRaises(ValueError):v.archive(row,p,True)
 def test_no_native_execution_and_env_no_credentials(self):
  with patch.dict(v.os.environ,{'PATH':'fixture','API_KEY':'fixture','NODE_OPTIONS':'evil','npm_config_arch':'wrong'},clear=True):self.assertEqual(v.environment(),{'PATH':'fixture'})
  with self.assertRaises(Exception):v.absolute('relative')
 def test_small_end_to_end_copy_uses_real_wrapper_result_and_preserves_source(self):
  with tempfile.TemporaryDirectory()as root:
   p=Path(root);source=p/'source';source.mkdir();(source/'package.json').write_text('{}');(source/'package-lock.json').write_text('{}');lock=p/'lock.json';node=p/'node';node.touch()
   wrapper={'version':'1','resolved':'https://registry.npmjs.org/@vscode/ripgrep/-/x.tgz','integrity':'sha512-AAAA','optionalDependencies':{'@vscode/ripgrep-win32-x64':'1'}};platform={'version':'1','resolved':'https://registry.npmjs.org/@vscode/ripgrep-win32-x64/-/x.tgz','integrity':'sha512-AAAA','os':['win32'],'cpu':['x64']};lock.write_text(json.dumps({'packages':{'node_modules/@vscode/ripgrep':wrapper,'node_modules/@vscode/ripgrep-win32-x64':platform}}))
   packages={wrapper['resolved']:archive([('package/package.json',b'{"name":"@vscode/ripgrep","version":"1"}',tarfile.REGTYPE)]),platform['resolved']:archive([('package/package.json',b'{"name":"@vscode/ripgrep-win32-x64","version":"1"}',tarfile.REGTYPE),('package/bin/rg.exe',b'fixture',tarfile.REGTYPE)])}
   (source/'package-lock.json').write_bytes(lock.read_bytes())
   out=p/'out'
   with patch.object(v,'archive',side_effect=lambda row,*a:packages[row['resolved']]),patch.object(v,'run_node',side_effect=[{'platform':'win32','arch':'x64','node':'v24.22.3'},{'rgPath':str(out/'node_modules/@vscode/ripgrep-win32-x64/bin/rg.exe')}]):
    result=v.prepare(source,out,lock,node,p/'cache',p/'report.json')
   self.assertTrue(result['passed']);self.assertTrue(result['sourceUnchanged']);self.assertEqual((source/'package-lock.json').read_bytes(),lock.read_bytes())
if __name__=='__main__':unittest.main(verbosity=2)
