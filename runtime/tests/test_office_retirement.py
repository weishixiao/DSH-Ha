#!/usr/bin/env python3
"""Pure Office retirement contracts; no real prefix or registry is read/written."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('office_decisions', ROOT / 'runtime/lib/engine_patch_decisions.py')
d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)


class OfficeRetirement(unittest.TestCase):
    def row(self):
        identity = {'version':d.LOCK_VERSION,'prefixTreeSha256':'tree'}
        replacement = {'kind':'versioned-replacement','contract':d.OFFICE_CONTRACT,'moduleSha256':d.OFFICE_MODULE_SHA}
        runs = {}
        for mode, n in d.OFFICE_MODES.items():
            output = ''.join('# '+k+' '+str(v)+'\n' for k,v in dict(tests=n,**{'pass':n},fail=0,skipped=0,cancelled=0,todo=0).items())
            output += '# REVIEWED_OFFICE_MEASURE '+json.dumps(d.office_measurement(mode))+'\n'
            output += '# REVIEWED_OFFICE_HOOK {"targetHookHits":1}\n'
            runs[mode] = {'command':['node','--test-reporter=tap','--input-type=module','-'],
                          'returnCode':0,'output':output,'stderr':'',
                          'outputSha256':hashlib.sha256(output.encode()).hexdigest(),
                          'stderrSha256':hashlib.sha256(b'').hexdigest()}
        inputs={'moduleSha256':d.OFFICE_MODULE_SHA,'testSha256':d.OFFICE_FIXTURE_SHA,
                'patchSha256':'patch','originalTestSha256':'original','implementationSha256':{'implementation':'fixed'}}
        replacement['originalTestSha256']='original'
        return {'patch':d.OFFICE_PATCH,'status':'upstream-satisfied','reason':'fixture',
                'patchSha256':'patch','testSha256':d.OFFICE_FIXTURE_SHA,'replacement':replacement,
                'evidence':{'identity':identity,'replacement':replacement,'nodeVersion':'v24.22.3',
                            'nodeSha256':'a'*64,'nodeSha256After':'a'*64,'inputsBefore':inputs,'inputsAfter':copy.deepcopy(inputs),'runs':runs}}, identity, replacement

    def validate(self, row, identity, replacement):
        with patch.object(d,'office_replacement_identity',return_value=replacement), patch.object(d,'canonical_sha',return_value='patch'), patch.object(d,'office_implementation_inputs',return_value={'implementation':'fixed'}):
            return d.validate_office_retirement(row, Path(ROOT.anchor)/'unused', identity)

    def test_full_office_row_verified(self):
        row,i,r=self.row();self.assertTrue(self.validate(row,i,r)['verified'])

    def test_status_and_replacement_tamper_rejected(self):
        row,i,r=self.row()
        for key,value in [('status','obsolete'),('patch','random-missing.diff'),('replacement',{'kind':'missing'})]:
            bad=copy.deepcopy(row);bad[key]=value
            with self.assertRaises(ValueError):self.validate(bad,i,r)

    def test_exact_node_and_identity_required(self):
        row,i,r=self.row()
        for key,value in [('nodeVersion','v26.13.1'),('identity',{'prefixTreeSha256':'changed'})]:
            bad=copy.deepcopy(row);bad['evidence'][key]=value
            with self.assertRaises(ValueError):self.validate(bad,i,r)

    def test_input_and_executable_binding_tamper_rejected(self):
        row,i,r=self.row()
        for key,value in [('inputsAfter',{}),('nodeSha256','not-a-sha')]:
            bad=copy.deepcopy(row);bad['evidence'][key]=value
            with self.assertRaisesRegex(ValueError,'input binding'):self.validate(bad,i,r)

    def test_implementation_drift_and_node_after_rejected(self):
        row,i,r=self.row()
        bad=copy.deepcopy(row);bad['evidence']['inputsBefore']['implementationSha256']={'implementation':'wrong'}
        bad['evidence']['inputsAfter']=copy.deepcopy(bad['evidence']['inputsBefore'])
        with self.assertRaisesRegex(ValueError,'input binding'):self.validate(bad,i,r)
        bad=copy.deepcopy(row);bad['evidence']['nodeSha256After']='b'*64
        with self.assertRaisesRegex(ValueError,'input binding'):self.validate(bad,i,r)

    def test_url_case_is_exact_on_posix_only_folded_on_windows(self):
        upper='file:///tmp/Office/%40deepseek/index.js'
        lower='file:///tmp/office/%40deepseek/index.js'
        self.assertNotEqual(d.office_url_key(upper,False),d.office_url_key(lower,False))
        self.assertEqual(d.office_url_key(upper,True),d.office_url_key(lower,True))
        self.assertEqual(d.OFFICE_FIXTURE,'runtime/sources/deepseek-harness/patches-alpha2/reviewed-office-lazy.test.mjs')

    def test_mode_missing_duplicate_counters_skip_and_output_hash_fail(self):
        row,i,r=self.row()
        for mode in d.OFFICE_MODES:
            bad=copy.deepcopy(row);bad['evidence']['runs'].pop(mode)
            with self.assertRaises(ValueError):self.validate(bad,i,r)
            for mutation in ['skip','hash','duplicate','hook','measurement','exit']:
                bad=copy.deepcopy(row);run=bad['evidence']['runs'][mode]
                if mutation=='skip':run['output']=run['output'].replace('# skipped 0','# skipped 1')
                if mutation=='hash':run['outputSha256']='changed'
                if mutation=='duplicate':run['output']+='# tests 1\n'
                if mutation=='hook':run['output']=run['output'].replace('"targetHookHits":1','"targetHookHits":0')
                if mutation=='measurement':run['output']=run['output'].replace('"sourceReads": 0','"sourceReads": 1')
                if mutation=='exit':run['returnCode']=1
                if mutation!='hash':run['outputSha256']=hashlib.sha256(run['output'].encode()).hexdigest()
                with self.assertRaises(ValueError,msg=mutation):self.validate(bad,i,r)

    def test_legacy_schema3_still_valid_and_team_pending(self):
        # Empty base registry is not accepted; each of the original three rows is
        # validated by its pre-existing branch. Isolate it to verify set rules.
        identity={'version':d.LOCK_VERSION}
        office,i,r=self.row()
        rows=[{'patch':n,'status':'pending-manual-review','reason':'pending','patchSha256':'p',
               'evidence':{'investigation':{'schema':1,'patch':n}}}for n in d.RETIREMENT_ORDER]
        tests=d.RETIREMENT_TESTS
        with patch.object(d,'lock_identity',return_value=identity),patch.object(d,'RETIREMENT_TESTS',{}),patch.object(d,'canonical_sha',return_value='p'):
            doc={'schema':3,'newline':'LF','identity':identity,'retirements':rows}
            result=d.validate_retirement(doc,Path('unused'));self.assertEqual(set(result),set(d.RETIREMENT_ORDER))
            self.assertTrue(all(not v['verified']for v in result.values()))
            rows.append(office)
            with patch.object(d,'validate_office_retirement',return_value={'verified':True,'reason':'office'}):
                result=d.validate_retirement(doc,Path('unused'));self.assertTrue(result[d.OFFICE_PATCH]['verified'])
                self.assertFalse(result[next(iter(d.RETIREMENT_PENDING))]['verified'])
                rows.append(copy.deepcopy(office))
                with self.assertRaises(ValueError):d.validate_retirement(doc,Path('unused'))

    def test_identity_checks_actual_old_absence_and_fixed_new_source(self):
        prefix=Path(ROOT.anchor)/'fake-prefix';root=Path(ROOT.anchor)/'fake-repo'
        old='node_modules/@deepseek-ai/dsh-office-to-pdf';new='node_modules/@deepseek-ai/dsh-office-kit'
        row={'version':d.LOCK_VERSION,'resolved':'https://registry.npmjs.org/exact.tgz','integrity':'sha512-reviewed'}
        def text(path,**kw):
            if path.name=='package-lock.json':return json.dumps({'packages':{new:row}})
            return json.dumps({'name':'@deepseek-ai/dsh-office-kit','version':d.LOCK_VERSION})
        def canon(path):
            if path.name==d.OFFICE_PATCH:return '6c72bebc7e9150bbe2ca9aa3af24c0605fa9270926203c89fb9f76873d2fc33e'
            if path.name=='office-converter-lazy.test.mjs':return '0cfd6739f5b56581db58e59a45ad52a1bba60d47d1993acecda362d7ad0a753f'
            return d.OFFICE_FIXTURE_SHA
        with patch.object(d.Path,'read_text',text),patch.object(d.Path,'exists',return_value=False),patch.object(d,'sha',side_effect=lambda p:d.OFFICE_MODULE_SHA if p.name=='index.js'else'package'),patch.object(d,'canonical_sha',side_effect=canon):
            value=d.office_replacement_identity(prefix,root);self.assertEqual(value['contract'],d.OFFICE_CONTRACT)
            with patch.object(d.Path,'exists',return_value=True):
                with self.assertRaisesRegex(ValueError,'old package'):d.office_replacement_identity(prefix,root)
            with patch.object(d,'sha',return_value='changed'):
                with self.assertRaisesRegex(ValueError,'source identity'):d.office_replacement_identity(prefix,root)

if __name__=='__main__':unittest.main(verbosity=2)
