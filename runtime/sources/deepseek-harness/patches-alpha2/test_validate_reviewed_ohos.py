#!/usr/bin/env python3
"""Failure-path tests for the reviewed OHOS acceptance runner (no runtime writes)."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SPEC = importlib.util.spec_from_file_location('reviewed_ohos', Path(__file__).with_name('validate-reviewed-ohos.py'))
v = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(v)


class ReviewedOhosTests(unittest.TestCase):
    def test_exact_counts_exit_and_zero_skips(self):
        good = dict(tests=2, **{'pass': 2, 'fail': 0, 'cancelled': 0, 'skipped': 0, 'todo': 0})
        self.assertTrue(v.accepted({'exitCode': 0, 'counts': good}, 2))
        for field in good:
            self.assertFalse(v.accepted({'exitCode': 0, 'counts': {**good, field: good[field] + 1}}, 2))
        for code in [1, None, -1]:
            self.assertFalse(v.accepted({'exitCode': code, 'counts': good}, 2))
        self.assertFalse(v.accepted({'exitCode': 0}, 2))

    def test_tap_requires_each_summary_exactly_once(self):
        text = '\n'.join('# %s %d' % (k, n) for k, n in [('tests', 2), ('pass', 2), ('fail', 0), ('cancelled', 0), ('skipped', 0), ('todo', 0)])
        self.assertEqual(v.counts(text)['tests'], 2)
        for bad in ['', '# tests 2\n', text + '\n# tests 2\n']:
            with self.assertRaises(ValueError):
                v.counts(bad)

    def test_clean_environment_excludes_injection_and_credentials(self):
        with patch.dict(os.environ, {'PATH': 'fixture', 'NODE_OPTIONS': '--import evil', 'DSH_PREFIX': 'evil',
                                     'OHOS_TEST_DSH_PREFIX': 'evil', 'API_KEY': 'fixture-secret',
                                     'NODE_V8_COVERAGE': 'evil', 'NODE_COMPILE_CACHE': 'evil', 'HTTP_PROXY': 'evil'}, clear=True):
            self.assertEqual(v.clean_environment(), {'PATH': 'fixture'})

    def test_fingerprint_detects_add_remove_and_mutation(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            empty = v.fingerprint(p)
            (p / 'x').write_bytes(b'one')
            one = v.fingerprint(p)
            (p / 'x').write_bytes(b'two')
            self.assertNotEqual(one, v.fingerprint(p))
            (p / 'x').unlink()
            self.assertEqual(empty, v.fingerprint(p))

    def test_absolute_paths_only(self):
        with self.assertRaises(Exception):
            v.absolute('relative')

    def test_complete_staging_and_stop_before_contract(self):
        class Chain:
            def walk(self, rt, repo, prefix, target, **kwargs):
                self.kwargs = kwargs
                kwargs['overlay_out'].update({'a.js': 'before-a', 'b.cjs': 'before-b'})
                return [{'patch': 'predecessor', 'status': 'blocked'}]
        class Runtime:
            def parse_unified_diff(self, text):
                return [('a.js', [('before-a', 'after-a')]), ('b.cjs', [('before-b', 'after-b')])]
            def apply_hunks(self, raw, hunks, label):
                old, new = hunks[0]
                if old != raw:
                    raise SystemExit('bad hunk')
                return new
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            candidate = p / 'candidate.diff'
            candidate.write_text('fixture')
            chain = Chain()
            overlay, staged, rows = v.stage(chain, Runtime(), p, {}, 'target.diff', candidate)
            self.assertEqual(staged, {'a.js': 'after-a', 'b.cjs': 'after-b'})
            self.assertEqual(overlay, staged)
            self.assertTrue(chain.kwargs['strict_ports'])
            self.assertEqual(chain.kwargs['stop_before'], 'target.diff')
            self.assertEqual(rows[0]['status'], 'blocked')
            with patch.object(Runtime, 'apply_hunks', side_effect=SystemExit('bad hunk')):
                with self.assertRaises(SystemExit):
                    v.stage(chain, Runtime(), p, {}, 'target.diff', candidate)

    def test_actual_module_hook_keeps_cjs_format_and_requires_hit(self):
        script = v.script_for(Path.cwd(), {'node_modules/test.cjs': 'module.exports=1;'},
                              'node_modules/test.cjs', Path(__file__).resolve())
        self.assertIn('commonjs', script)
        self.assertIn('hits!==1', script)
        self.assertIn('REVIEWED_OHOS_MODULE', script)

    def test_hmr_case_has_fixed_count_and_persistent_real_stream_fixture(self):
        original, candidate, fixture, expected = v.CASES['client-hmr-idle']
        self.assertEqual(original, 'ohos-client-hmr-idle.diff')
        self.assertEqual(candidate, 'ohos-client-hmr-idle-alpha2.diff')
        self.assertEqual(expected, 4)
        self.assertTrue((v.HERE / fixture).is_file())

    def test_hook_script_contains_full_predecessor_modules(self):
        dependency = 'node_modules/@deepseek-ai/cordis/lib/index.js'
        target = 'node_modules/@deepseek-ai/dsh-client-hmr/lib/index.js'
        script = v.script_for(Path.cwd(), {dependency: 'export const predecessor=42;',
                                          target: 'export const target=1;'},
                              target, Path(__file__).resolve())
        self.assertIn('predecessor=42', script)
        self.assertIn('target=1', script)
        self.assertIn('loadedOverlayUrls', script)
        self.assertIn('moduleHookHits', script)

    def test_execute_records_hook_evidence_and_rejects_missing_evidence(self):
        text = '\n'.join('# %s %d' % (k, n) for k, n in [('tests', 4), ('pass', 4), ('fail', 0), ('cancelled', 0), ('skipped', 0), ('todo', 0)])
        evidence = {'moduleHookHits': 1, 'loadedOverlayUrls': ['file:///fixture/cordis.js']}
        run = v.subprocess.CompletedProcess(['node'], 0,
                    text + '\n# REVIEWED_OHOS_HOOK ' + json.dumps(evidence) + '\n'
                    + '# REVIEWED_MARKET_BOUNDARY ' + json.dumps({'execaLoads': 1, 'execaCalls': 6, 'spawnAttempts': 0,
                        'resolutions': [{'specifier': 'execa', 'parentURL': 'file:///target.mjs'}]}) + '\n', '')
        with patch.object(v.subprocess, 'run', return_value=run):
            result = v.execute(Path('/node'), '', Path.cwd(), 1)
        self.assertEqual(result['moduleHookHits'], 1)
        self.assertEqual(result['loadedOverlayUrls'], evidence['loadedOverlayUrls'])
        self.assertTrue(v.market_boundary_passed(result))
        for output in [text, run.stdout + '# REVIEWED_OHOS_HOOK {}\n']:
            run.stdout = output
            with patch.object(v.subprocess, 'run', return_value=run):
                result = v.execute(Path('/node'), '', Path.cwd(), 1)
            self.assertIn('error', result)
            self.assertFalse(v.accepted(result, 4))

    def test_syntax_failure_and_timeout_are_nonzero_acceptance(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            with patch.object(v.subprocess, 'run', side_effect=v.subprocess.TimeoutExpired(['node'], 0.1)):
                result = v.execute(p / 'node', '', p, 0.1)
            self.assertIsNone(result['exitCode'])
            self.assertFalse(v.accepted(result, 2))

    def test_main_failures_report_nonzero_with_hashes(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            prefix = p / 'prefix'
            package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True)
            package.write_text(json.dumps({'version': '0.2.3-alpha.2'}))
            node = p / 'node'
            node.touch()
            report = p / 'report.json'
            argv = ['--prefix', str(prefix), '--node', str(node), '--report', str(report), '--work-dir', str(p / 'work')]
            for failure in [SystemExit('candidate does not apply'), ValueError('unregistered port')]:
                with patch.object(v, 'validate', side_effect=failure), patch.object(v, 'input_fingerprint', return_value={'fixture': 'hash'}), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(v.main(argv), 1)
                doc = json.loads(report.read_text())
                self.assertFalse(doc['passed'])
                self.assertTrue(doc['prefixUnchanged'])
                self.assertEqual(doc['prefixBeforeSha256'], doc['prefixAfterSha256'])
                self.assertIn(str(failure), doc['error'])

    def test_network_web_fixed_counts_and_targets(self):
        self.assertEqual(v.CASES['network-transport'][3], 7)
        self.assertEqual(v.CASES['web-converter-lazy'][3], 3)
        self.assertEqual(len(v.TARGETS['network-transport']), 2)
        for name in ['network-transport', 'web-converter-lazy']:
            self.assertTrue((v.HERE / v.CASES[name][2]).is_file())

    def test_web_table_break_accepts_hard_break_spaces_but_requires_br(self):
        import re
        fixture = (v.HERE / 'reviewed-ohos-web-converter.test.mjs').read_text(encoding='utf-8')
        patterns = re.findall(r'assert\.match\(rendered, /(one[^\n]*two)/\);', fixture)
        self.assertEqual(len(patterns), 1)
        pattern = patterns[0]
        for text in ['| one<br>two |', '| one  <br>two |']:
            self.assertRegex(text, pattern)
        for text in ['| onetwo |', '| one two |', '| one  two |', '| one\ntwo |',
                     '| one <br>two |', '| one   <br>two |']:
            self.assertNotRegex(text, pattern)

    def test_market_fixed_case_and_export_only_instrumentation(self):
        original, candidate, fixture, expected = v.CASES['market-git-unavailable']
        self.assertEqual(original, 'ohos-market-git-unavailable.diff')
        self.assertEqual(candidate, 'ohos-market-git-unavailable-alpha2.diff')
        self.assertEqual(expected, 4)
        target = v.TARGETS['market-git-unavailable'][0]
        original_source = 'const RepositoryCache = class { async git(repository,args,signal) { return args; } };'
        script = v.script_for(Path.cwd(), {target: original_source}, target, v.HERE / fixture, market=True)
        modules = json.loads(script.split('const modules = ', 1)[1].split(';\nconst wanted = ', 1)[0])
        record = modules[v.unquote((Path.cwd() / target).as_uri()).casefold()]
        self.assertEqual(record['source'], original_source + '\nexport { RepositoryCache };\n')
        self.assertEqual(record['format'], 'module')
        changes = v.instrumentation_for(target, market=True)
        self.assertEqual(changes[0]['kind'], 'append-export')
        self.assertEqual(changes[0]['export'], 'RepositoryCache')
        self.assertEqual(v.instrumentation_for(target), [])

    def test_market_fixture_calls_real_three_argument_commit_with_io_boundaries(self):
        fixture = (v.HERE / v.CASES['market-git-unavailable'][2]).read_text(encoding='utf-8')
        self.assertNotIn('new Function', fixture)
        self.assertNotIn('source.slice(', fixture)
        self.assertNotIn('RepositoryCache.prototype.', fixture)
        self.assertNotIn('cache.git =', fixture)
        self.assertNotIn('cache.commit =', fixture)
        self.assertIn("cache.commit(repository, { kind: 'head' }, new AbortController().signal)", fixture)
        self.assertIn("specifier === 'execa'", fixture)
        self.assertIn("specifier === 'node:fs/promises'", fixture)
        self.assertIn('boundaryFor(specifier, context.parentURL, moduleUrl)', fixture)
        self.assertIn('UNMOCKED_PROCESS_TRIPWIRE', fixture)
        self.assertIn('childProcess.ChildProcess.prototype.spawn', fixture)
        self.assertIn("['update-ref', 'refs/dsh/' + sha, sha]", fixture)

    def test_market_resolver_handles_actual_parent_import_and_require(self):
        import shutil
        import subprocess
        fixture = (v.HERE / 'reviewed-ohos-market-git.test.mjs').read_text(encoding='utf-8')
        functions = 'function normalizedModuleUrl' + fixture.split('function normalizedModuleUrl', 1)[1].split('const virtual =', 1)[0]
        node = shutil.which('node')
        self.assertIsNotNone(node, 'Node is required for the real dependency resolution contract test')
        script = functions + r'''
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
const parent = new URL('./logic market parent.mjs', import.meta.url).href;
const cjsParent = new URL('./logic market require.mjs', import.meta.url).href;
const wrapper = new URL('./logic execa wrapper.cjs', import.meta.url).href;
let selected = parent.toUpperCase(), resolutions = [], loads = 0;
const hook = registerHooks({
  resolve(specifier, context, next) {
    if (specifier === parent || specifier === cjsParent) return {url:specifier,shortCircuit:true};
    const kind = boundaryFor(specifier, context.parentURL, selected);
    if (kind === 'execa') {
      resolutions.push({specifier,parentURL:context.parentURL});
      return {url:wrapper,shortCircuit:true};
    }
    return next(specifier, context);
  },
  load(url, context, next) {
    if (url === parent) return {format:'module',shortCircuit:true,
      source:'import { execa } from "execa"; export default await execa("git");'};
    if (url === cjsParent) return {format:'module',shortCircuit:true,
      source:'import {createRequire} from "node:module"; export default await createRequire(import.meta.url)("execa").execa("git");'};
    if (url === wrapper) { loads++; return {format:'commonjs',shortCircuit:true,
      source:'exports.execa = async file => ({fixture:true,file});'}; }
    return next(url, context);
  }
});
try {
  assert.deepEqual((await import(parent)).default,{fixture:true,file:'git'});
  selected = cjsParent.toUpperCase();
  assert.deepEqual((await import(cjsParent)).default,{fixture:true,file:'git'});
  assert.equal(loads,1);
  assert.equal(resolutions.length,2);
  assert.equal(resolutions[0].specifier,'execa');
  assert.equal(resolutions[0].parentURL,parent);
  assert.equal(resolutions[1].parentURL,cjsParent);
  assert.equal(boundaryFor('execa',new URL('./other.mjs',parent).href,selected),undefined);
} finally { hook.deregister(); }
'''
        run = subprocess.run([node, '--input-type=module', '-'], input=script,
                             encoding='utf-8', capture_output=True, timeout=10, env=v.clean_environment())
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_market_boundary_requires_real_wrapper_calls_and_zero_spawn(self):
        evidence = {'execaLoads': 1, 'execaCalls': 6, 'spawnAttempts': 0,
                    'resolutions': [{'specifier': 'execa', 'parentURL': 'file:///actual-parent.mjs'}]}
        self.assertTrue(v.market_boundary_passed({'marketBoundary': evidence}))
        for key, value in [('execaLoads', 0), ('execaCalls', 0), ('spawnAttempts', 1), ('resolutions', [])]:
            self.assertFalse(v.market_boundary_passed({'marketBoundary': {**evidence, key: value}}))
        self.assertFalse(v.market_boundary_passed({}))

    def test_network_requires_both_real_module_hits_once(self):
        prefix = Path.cwd()
        targets = v.TARGETS['network-transport']
        expected = {v.unquote((prefix / rel).as_uri()).casefold(): 1 for rel in targets}
        self.assertTrue(v.module_hits_match({'requiredModuleHookHits': expected}, prefix, targets))
        for bad in [{}, {**expected, next(iter(expected)): 0}, {**expected, next(iter(expected)): 2}]:
            self.assertFalse(v.module_hits_match({'requiredModuleHookHits': bad}, prefix, targets))
        overlay = {rel: 'export const fixture=1;' for rel in targets}
        script = v.script_for(prefix, overlay, targets[0], Path(__file__).resolve(), required_targets=targets)
        for rel in targets:
            self.assertIn(v.unquote((prefix / rel).as_uri()).casefold(), script)
        self.assertIn('requiredModuleHookHits', script)

    def test_input_hash_drift_fails_even_with_green_cases_and_unchanged_prefix(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            prefix = p / 'prefix'
            package = prefix / 'node_modules/@deepseek-ai/dsh/package.json'
            package.parent.mkdir(parents=True)
            package.write_text(json.dumps({'version': '0.2.3-alpha.2'}))
            node = p / 'node'
            node.touch()
            report = p / 'report.json'
            argv = ['--prefix', str(prefix), '--node', str(node), '--report', str(report), '--work-dir', str(p / 'work')]
            with patch.object(v, 'validate', return_value=[{'passed': True} for _ in v.CASES]), \
                 patch.object(v, 'input_fingerprint', side_effect=[{'fixture': 'before'}, {'fixture': 'after'}]), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(v.main(argv), 1)
            doc = json.loads(report.read_text())
            self.assertTrue(doc['prefixUnchanged'])
            self.assertFalse(doc['inputsUnchanged'])
            self.assertFalse(doc['passed'])

    def test_main_rejects_output_inside_prefix(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            node = p / 'node'
            node.touch()
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                v.main(['--prefix', str(p), '--node', str(node), '--report', str(p / 'report'), '--work-dir', str(p / 'work')])


if __name__ == '__main__':
    unittest.main(verbosity=2)
