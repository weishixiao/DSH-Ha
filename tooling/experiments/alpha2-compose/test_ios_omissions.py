"""Focused exact-omission checks; no npm, runtime build, or production edits.

Optional independent evidence check:
  IOS_REVIEW_EVIDENCE=/path/to/evidence python -B test_ios_omissions.py
The synthetic parser below isolates the REAL auditImports omission checks; it
is not an esbuild parsing/resolution or full-runtime acceptance test.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIXTURE = HERE / 'fixtures/ios-dynamic-omissions.json'
BASH = 'runtime/ohos/process/build/just-bash/index.js'
GUEST_FS = 'runtime/ios/guest/overrides/node_modules/@deepseek-ai/dsh-fs-local/lib/index.js'
# Independently transcribed from Linux47037906742 files/inventory, not the OH fixture.
IDENTITIES = {
    'node_modules/@deepseek-ai/dsh-fs-local/lib/index.js': '6926847a83f1847d1275c68b7db10edc1b4a86541c6ea18d2d583d4747fb01da',
    'node_modules/@deepseek-ai/dsh-host-directory-picker-native/lib/index.js': 'ba6332090bdfbe262d7f3b38b03c9702c09df508ca65a9ee0ec3030f17663c50',
    'node_modules/@deepseek-ai/dsh-host-directory-picker-native/lib/worker.cjs': '434946b4a825fb5c510757fffc14ac4103130f92174903bb83ad2376cfb61ba1',
    'node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/index.js': 'bed57721841f7b08da2ad1024f80edc738020bb94fa39b3a8c8143f6146a8c98',
    'node_modules/@deepseek-ai/dsh-session-persistence-jsonl/lib/worker.cjs': '2c215606fbcc03d08e2fd2a4e095b3cf4a861c2c9752c99da468bcedd3575a82',
    'node_modules/@deepseek-ai/dsh-session-persistence-sqlite/lib/index.js': '51197dae8da1436cb6c08388c8be3f7e5fa6c56c50c65cdc38ddddb12d80a40a',
    'node_modules/@deepseek-ai/dsh-util-ripgrep/lib/index.js': 'b5bdbaf6ac4b4f0e22863a29d4583c02864bfb4e86c9a59723922c2bbd4a818c',
    'node_modules/proxy-agent-negotiate/dist/index.js': 'c3347d1911dfc848bac9a9da71fd08c39e02d7bd2f38a87547e922f1f91237cb',
    GUEST_FS: 'e7631a4477a9282eda6d70d504879489700cd346ab1036a028a61d7d61fde449',
    BASH: 'ec37d28f5ba9475da8a7b11b981a343974c6ac245fe8845d3a82a65018fbe52e',
}
EXPECTED = {(name, 'koffi'): 1 for name in IDENTITIES if name not in (
    BASH, 'node_modules/proxy-agent-negotiate/dist/index.js',
    'node_modules/@deepseek-ai/dsh-util-ripgrep/lib/index.js')}
EXPECTED.update({
    ('node_modules/proxy-agent-negotiate/dist/index.js', 'kerberos'): 1,
    ('node_modules/@deepseek-ai/dsh-util-ripgrep/lib/index.js', '@vscode/ripgrep'): 1,
    (BASH, './chunks/flag-coverage-EDO3VM43.js'): 1,
    (BASH, './chunks/js-exec-NDLXDUBN.js'): 2,
    (BASH, './chunks/python3-SDFCGIU4.js'): 2,
    (BASH, './chunks/sqlite3-7MBPFI6W.js'): 1,
    (BASH, './chunks/tar-BNHPWTOY.js'): 1,
})


class FixtureTests(unittest.TestCase):
    def test_exact_unique_set_hashes_and_occurrences(self):
        rows = json.loads(FIXTURE.read_bytes())
        self.assertEqual(len(rows), 14)
        self.assertEqual(sum(row['occurrences'] for row in rows), 16)
        self.assertEqual({(row['importer'], row['specifier']): row['occurrences']
                          for row in rows}, EXPECTED)
        for row in rows:
            self.assertEqual(set(row), {'importer', 'specifier', 'occurrences',
                                        'importerSha256', 'reason'})
            self.assertEqual(row['importerSha256'], IDENTITIES[row['importer']])
            self.assertTrue(row['reason'].strip())

    @unittest.skipUnless(os.environ.get('IOS_REVIEW_EVIDENCE'), 'Set IOS_REVIEW_EVIDENCE for external Linux evidence')
    def test_actual_inventory_and_imports_not_errors(self):
        evidence = Path(os.environ['IOS_REVIEW_EVIDENCE'])
        audit = json.loads((evidence / 'ios-review-audit.json').read_bytes())
        inventory = json.loads((evidence / 'ios-review-importers.json').read_bytes())['files']
        files = {row['path']: row['sha256'] for row in audit['files']}
        rows = json.loads(FIXTURE.read_bytes())
        for row in rows:
            name, specifier = row['importer'], row['specifier']
            self.assertEqual(files[name], row['importerSha256'])
            self.assertEqual(inventory[name]['sha256'], row['importerSha256'])
            occurrences = [entry for entry in audit['imports'] if entry['importer'] == name
                           and entry['specifier'] == specifier and entry['kind'] == 'dynamic-import']
            self.assertEqual(len(occurrences), row['occurrences'])
            self.assertTrue(all(entry.get('missing') for entry in occurrences))
        # Guest static closure and the two guest-loader-relative dynamic edges are
        # deliberately absent: loader repair belongs to a different change.
        for entry in audit['imports']:
            if entry['kind'] == 'import-statement' and entry.get('missing'):
                self.assertNotIn((entry['importer'], entry['specifier']), EXPECTED)


class AuditorBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = os.environ.get('NODE') or shutil.which('node')
        if not cls.node:
            raise RuntimeError('Node is required to exercise the real auditImports validator')

    def audit(self, kind='dynamic-import', count=2, change=None, append_bytes=b''):
        with tempfile.TemporaryDirectory(prefix='ios-omission-test-') as temporary:
            base = Path(temporary)
            payload = base / 'payload'
            payload.mkdir()
            original = b'// fixed synthetic importer bytes\n'
            (payload / 'entry.js').write_bytes(original + append_bytes)
            tools = base / 'parser'
            package = tools / 'node_modules/esbuild'
            package.mkdir(parents=True)
            (tools / 'package.json').write_text('{}', encoding='utf-8')
            # Test-controlled parse output; the real auditor still owns module
            # resolution, byte hashing, count validation, static/stale rejection.
            entries = [{'kind': kind, 'path': './omitted.js'}] * count
            parser = ('exports.version="0.27.3"; exports.build=async options=>({'
                      'warnings:[],metafile:{outputs:Object.fromEntries(options.entryPoints.map(e=>'
                      '[e.out,{entryPoint:e.in,imports:' + json.dumps(entries) + '}]))}});')
            (package / 'index.js').write_text(parser, encoding='utf-8')
            exception = {'importer': 'entry.js', 'specifier': './omitted.js',
                         'occurrences': 2, 'importerSha256': hashlib.sha256(original).hexdigest(),
                         'reason': 'Synthetic unreachable branch for validator tests only'}
            exceptions = [exception]
            if change:
                change(exceptions)
            script = ("import {auditImports} from " + json.dumps((ROOT / 'runtime/ohos/package/audit-imports.mjs').as_uri())
                      + ';const report=await auditImports(' + json.dumps(str(payload)) + ','
                      + json.dumps(str(tools)) + ',' + json.dumps(exceptions)
                      + ');console.log(JSON.stringify(report));')
            checked = subprocess.run([self.node, '--experimental-import-meta-resolve', '--input-type=module',
                                      '-e', script], text=True, capture_output=True, check=True)
            return json.loads(checked.stdout)

    def assert_rejected(self, report, message):
        self.assertFalse(report['passed'])
        self.assertTrue(any(message in row['message'] for row in report['errors']))

    def test_exact_sha_and_two_occurrences_accepted(self):
        report = self.audit()
        self.assertTrue(report['passed'])
        self.assertEqual(report['errors'], [])

    def test_wrong_hash_rejected(self):
        report = self.audit(change=lambda rows: rows[0].update(importerSha256='0' * 64))
        self.assert_rejected(report, 'evidence differs')

    def test_actual_byte_drift_rejected(self):
        self.assert_rejected(self.audit(append_bytes=b' '), 'evidence differs')

    def test_wrong_occurrence_count_rejected(self):
        self.assert_rejected(self.audit(count=1), 'evidence differs')

    def test_matching_hash_static_import_still_rejected(self):
        self.assert_rejected(self.audit(kind='import-statement'), 'Unresolved static import')

    def test_unlisted_dynamic_rejected(self):
        self.assert_rejected(self.audit(change=lambda rows: rows.clear()), 'unlisted dynamic import')

    def test_unused_exception_rejected(self):
        def extra(rows):
            stale = copy.deepcopy(rows[0])
            stale['specifier'] = './stale.js'
            rows.append(stale)
        self.assert_rejected(self.audit(change=extra), 'Unused or stale')

    def test_empty_reason_rejected(self):
        self.assert_rejected(self.audit(change=lambda rows: rows[0].update(reason='')), 'evidence differs')


if __name__ == '__main__':
    unittest.main()
