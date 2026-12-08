"""Private pure/temp-tree tests only; no npm execution or prepared runtime claim."""
import copy,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[2]

def load(rel,name):
 s=importlib.util.spec_from_file_location(name,ROOT/rel);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
p=load('runtime/ohos/package/prepare-inputs.py','private_prepare')
c=load('runtime/ohos/package/compose-runtime.py','private_compose')

class ExternalInputsTests(unittest.TestCase):
 def test_default_sources_unchanged(self):
  root=Path('/repo');self.assertEqual(p.patch_sources(root),(root/'runtime/patches',root/'runtime/patches/pins.json'))
 def test_missing_pairs_reject(self):
  for directory,pins in ((Path('/patches'),None),(None,Path('/pins'))):
   with self.assertRaisesRegex(ValueError,'supplied together'):p.patch_sources(Path('/repo'),directory,pins)
   with self.assertRaisesRegex(ValueError,'supplied together'):c.check_patches(Path('/repo'),Path('/prefix'),Path('/report'),'v',patches_dir=directory,patch_pins=pins)
 def binding(self):
  return {'patchesDir':'external','pinsPath':'pins','pinsSha256':'a','selected':['seam'],
   'inputSha256':'identity','inputs':{'dshVersion':'0.2.3-alpha.2','retirement':{'registrySha256':'registry','identity':{'prefixTreeSha256':'pristine'}},'patches':[{'name':'seam','sha256':'candidate','pins':{'file':{'before':'old','after':'new'}}}]}}
 def test_wrong_report_pins_inputs_reject(self):
  b=self.binding();report={'selected':b['selected'],'inputSha256':b['inputSha256'],'inputs':b['inputs'],'target':'ohos','dshVersion':'0.2.3-alpha.2'}
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'report.json';path.write_text(json.dumps(report));p.verify_patch_report(path,b)
   for key,value in [('selected',[]),('inputSha256','wrong'),('inputs',{'wrong':'pins'}),('target','android'),('dshVersion','0.2.2')]:
    bad={**report,key:value};path.write_text(json.dumps(bad))
    with self.assertRaisesRegex(ValueError,'differs'):p.verify_patch_report(path,b)
 def test_receipt_selection_and_final_files_required(self):
  config={'installation':{'npmVersion':'fixed'},'nodeVersion':'24.22.3'};b=self.binding();receipt={'schema':1,**config,'patchSelection':b,'files':{'dsh':[],'process':[],'bridge':[]}}
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'receipt';path.write_text(json.dumps(receipt))
   with patch.object(p,'prefix_files',return_value=[]):p.verify_inputs(path,config,Path('/dsh'),Path('/process'),patch_selection=b)
   changed=copy.deepcopy(b);changed['pinsSha256']='changed'
   with patch.object(p,'prefix_files',return_value=[]):
    with self.assertRaisesRegex(ValueError,'selected patch'):p.verify_inputs(path,config,Path('/dsh'),Path('/process'),patch_selection=changed)
   with patch.object(p,'prefix_files',return_value=[{'path':'tampered'}]):
    with self.assertRaisesRegex(ValueError,'bytes/file set'):p.verify_inputs(path,config,Path('/dsh'),Path('/process'),patch_selection=b)
 def test_patch_binding_real_external_sources_and_retirement_forwarded(self):
  module=Mock();module.select_dsh_patches.return_value=(['seam'],['seam','retired']);module.retirement_selection.return_value=(['seam'],{'registrySha256':'registry'});module.dsh_patch_inputs.return_value=({'dshVersion':'alpha','patches':[]},'identity')
  with tempfile.TemporaryDirectory() as d:
   directory=Path(d);pins=directory/'pins.json';pins.write_text('{}');spec=Mock();spec.loader.exec_module=Mock()
   with patch.object(importlib.util,'spec_from_file_location',return_value=spec),patch.object(importlib.util,'module_from_spec',return_value=module):
    b=p.patch_binding(directory,{'dshVersion':'alpha'},directory,pins,'registry','pristine')
   module.select_dsh_patches.assert_called_once_with({},str(directory),'ohos');module.retirement_selection.assert_called_once_with(['seam'],'alpha','registry','pristine');module.dsh_patch_inputs.assert_called_once_with({},str(directory),['seam'],'ohos','alpha',{'registrySha256':'registry'})
   self.assertEqual(b['pinsSha256'],p.digest(pins.read_bytes()))
 def test_compose_checks_external_final_pins(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);prefix=root/'prefix';prefix.mkdir();(prefix/'file').write_bytes(b'final');directory=root/'external';directory.mkdir();pins=directory/'pins.json';names=['ohos-hap-native-libraries.diff','zzzzzzzzzzzz-ohos-composition.diff'];doc={'patches':{name:{'alpha':{'file':{'after':c.digest(b'final')}}} for name in names}};pins.write_text(json.dumps(doc));report=root/'report';report.write_text(json.dumps({'selected':names,'inputSha256':'identity','target':'ohos','dshVersion':'alpha'}));module=Mock();module.select_dsh_patches.return_value=(names,names);module.retirement_selection.return_value=(names,None);module.dsh_patch_inputs.return_value=({},'identity');spec=Mock()
   with patch.object(c.importlib.util,'spec_from_file_location',return_value=spec),patch.object(c.importlib.util,'module_from_spec',return_value=module):
    self.assertEqual(c.check_patches(root,prefix,report,'alpha',patches_dir=directory,patch_pins=pins),'identity')
    report.write_text(json.dumps({'selected':names,'inputSha256':'wrong','target':'ohos','dshVersion':'alpha'}))
    with self.assertRaisesRegex(ValueError,'actual --target'):c.check_patches(root,prefix,report,'alpha',patches_dir=directory,patch_pins=pins)
   self.assertEqual(module.dsh_patch_inputs.call_args.args[1],str(directory))
 def test_prepare_keeps_real_npm_and_final_receipt_order(self):
  text=(ROOT/'runtime/ohos/package/prepare-inputs.py').read_text()
  self.assertLess(text.index("run(name + '-npm-ci'"),text.index("run('ohos-patches'"))
  self.assertLess(text.index("run('ohos-patches'"),text.index("'files': {name: prefix_files"))
  self.assertNotIn('copytree',text);self.assertNotIn('hardlink',text[text.index('def prepare('):])
  self.assertIn("patch_command.extend(['--patches', str(directory), '--pins', str(pin_path)])",text)
  self.assertIn("if after != binding: raise ValueError",text)

 def test_default_receipt_remains_compatible(self):
  config={'installation':{'npmVersion':'fixed'},'nodeVersion':'24.22.3'};receipt={'schema':1,**config,'files':{'dsh':[],'process':[],'bridge':[]}}
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'receipt';path.write_text(json.dumps(receipt))
   with patch.object(p,'prefix_files',return_value=[]):self.assertEqual(p.verify_inputs(path,config,Path('/dsh'),Path('/process')),p.digest(p.encoded(receipt)))
 def test_retirement_pair_failure_not_swallowed(self):
  module=Mock();module.select_dsh_patches.return_value=(['seam'],['seam']);module.retirement_selection.side_effect=ValueError('registry and pristine must be supplied together');spec=Mock()
  with tempfile.TemporaryDirectory() as d:
   directory=Path(d);pins=directory/'pins.json';pins.write_text('{}')
   with patch.object(importlib.util,'spec_from_file_location',return_value=spec),patch.object(importlib.util,'module_from_spec',return_value=module):
    with self.assertRaisesRegex(ValueError,'supplied together'):p.patch_binding(directory,{'dshVersion':'alpha'},directory,pins,'registry',None)
   module.dsh_patch_inputs.assert_not_called()

 def test_relative_retirement_pair_forwarded_as_same_absolute_inputs(self):
  import os
  with tempfile.TemporaryDirectory() as d:
   base=Path(d);repo=base/'repo';caller=base/'caller';caller.mkdir();evidence=caller/'evidence';evidence.mkdir();registry=evidence/'registry.json';registry.write_text('{}');pristine=evidence/'pristine';pristine.mkdir();external=base/'patches';external.mkdir();pins=external/'pins.json';pins.write_text('{}')
   for source in ('runtime/locks/dsh-alpha','runtime/ohos/process','runtime/bridge/dsh-go-bridge'):
    folder=repo/source;folder.mkdir(parents=True)
    for name in ('package.json','package-lock.json'):(folder/name).write_text('{}')
   helper=repo/'runtime/ohos/native/hap-loader';helper.mkdir(parents=True)
   for name in ('index.cjs','package.json'):(helper/name).write_text('{}')
   (repo/'LICENSE').write_text('fixture')
   out=base/'out';binding=self.binding();config={'dshVersion':'alpha','nodeVersion':'24.22.3','installation':{'npmVersion':'fixed','arguments':['ci','--ignore-scripts']}}
   args=SimpleNamespace(out=out,contract=None,node=base/'node',npm=base/'npm',cache=base/'cache',offline=False,patches_dir=external,patch_pins=pins,retirement_registry=Path('evidence/registry.json'),retirement_prefix=Path('evidence/pristine'))
   commands=[]
   def run(command,cwd,**kwargs):
    commands.append((command,cwd))
    if command[-1]=='--version':return SimpleNamespace(returncode=0,stdout='v24.22.3' if command[0]==str(args.node) else 'fixed',stderr='')
    if 'patch-dsh' in command:
     self.assertEqual(command[command.index('--retirement-registry')+1],str(registry.resolve()));self.assertEqual(command[command.index('--retirement-prefix')+1],str(pristine.resolve()));self.assertEqual(cwd,repo)
     (out/'target-report.json').write_text(json.dumps({'selected':binding['selected'],'inputSha256':binding['inputSha256'],'inputs':binding['inputs'],'target':'ohos','dshVersion':'0.2.3-alpha.2'}))
    else:(Path(cwd)/'node_modules').mkdir()
    return SimpleNamespace(returncode=0,stdout='',stderr='')
   previous=Path.cwd()
   try:
    os.chdir(caller)
    with patch.object(p,'__file__',str(repo/'runtime/ohos/package/prepare-inputs.py')),patch.object(p,'load_contract',return_value=(base/'unused',config)),patch.object(p,'patch_binding',return_value=binding) as bind,patch.object(p.subprocess,'run',side_effect=run),patch('builtins.print'):
     p.prepare(args)
    self.assertEqual(bind.call_count,2)
    for call in bind.call_args_list:self.assertEqual(call.args[-2:],(registry.resolve(),pristine.resolve()))
   finally:os.chdir(previous)
   self.assertEqual(sum('patch-dsh' in command for command,_ in commands),1)
 def test_retirement_pair_missing_rejected_before_resolve(self):
  for registry,prefix in ((Path('missing'),None),(None,Path('missing'))):
   with self.assertRaisesRegex(ValueError,'supplied together'):p.retirement_paths(registry,prefix)
  self.assertEqual(p.retirement_paths(),(None,None))

if __name__=='__main__':unittest.main()
