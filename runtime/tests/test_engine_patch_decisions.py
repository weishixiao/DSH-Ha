#!/usr/bin/env python3
"""Reject stale retirement receipts and retain ordinary hunk-replay semantics."""
import copy
import hashlib
import importlib.util
import json
import tempfile
from pathlib import Path
import unittest
import sys
import subprocess
from unittest.mock import patch

RUNTIME = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('decisions', RUNTIME / 'lib/engine_patch_decisions.py')
decisions = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(decisions)


class PatchDecisions(unittest.TestCase):
    def setUp(self):
        self.document = json.loads(decisions.DECISIONS.read_text(encoding='utf-8'))
        self.source = json.loads((RUNTIME / 'sources/deepseek-harness/source.json').read_text(encoding='utf-8'))['sha256']
        self.name = self.document['decisions'][0]['patch']

    def test_checked_in_receipt_is_bound_to_original_inputs(self):
        self.assertEqual(len(self.document['decisions']), 1)
        row = self.document['decisions'][0]
        digest = row['evidence']['prefixTreeSha256']
        self.assertTrue(decisions.validate(self.document, self.source, prefix_digest=digest)[self.name]['verified'])

    def test_no_prefix_or_different_prefix_keeps_decision_planned(self):
        self.assertFalse(decisions.validate(self.document, self.source)[self.name]['verified'])
        self.assertFalse(decisions.validate(self.document, self.source, prefix_digest='different')[self.name]['verified'])

    def test_source_patch_and_test_changes_reject_evidence(self):
        with self.assertRaisesRegex(ValueError, 'source identity'):
            decisions.validate(self.document, 'another-source')
        for target in ('patchSha256', 'testSha256'):
            document = copy.deepcopy(self.document)
            row = document['decisions'][0]
            (row if target == 'patchSha256' else row['verification'])[target] = 'changed'
            with self.assertRaisesRegex(ValueError, 'hash differs'):
                decisions.validate(document, self.source)

    def test_failed_skipped_or_forged_output_rejects_evidence(self):
        for before, after in (('# fail 0', '# fail 1'), ('# skipped 0', '# skipped 1'), ('# tests 12', '# tests 0')):
            document = copy.deepcopy(self.document)
            evidence = document['decisions'][0]['evidence']
            evidence['output'] = evidence['output'].replace(before, after)
            evidence['outputSha256'] = hashlib.sha256(evidence['output'].encode()).hexdigest()
            with self.assertRaisesRegex(ValueError, 'did not pass'):
                decisions.validate(document, self.source)
        document = copy.deepcopy(self.document)
        document['decisions'][0]['evidence']['output'] += '# changed\n'
        with self.assertRaisesRegex(ValueError, 'evidence differs'):
            decisions.validate(document, self.source)

    def test_duplicate_or_changed_command_rejects_decision(self):
        document = copy.deepcopy(self.document)
        document['decisions'].append(copy.deepcopy(document['decisions'][0]))
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            decisions.validate(document, self.source)
        document = copy.deepcopy(self.document)
        document['decisions'][0]['verification']['command'].append('--test-skip-pattern=.*')
        with self.assertRaisesRegex(ValueError, 'command'):
            decisions.validate(document, self.source)

    def test_assess_only_promotes_matching_prefix_and_preserves_replay_status(self):
        spec = importlib.util.spec_from_file_location('engine_source', RUNTIME / 'lib/engine_source.py')
        engine = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(engine)
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source'
            prefix = Path(directory) / 'prefix'
            source.mkdir()
            prefix.mkdir()
            (source / 'package.json').write_text(json.dumps({'version': '0.2.3-alpha.2'}))
            digest = self.document['decisions'][0]['evidence']['prefixTreeSha256']
            with patch.object(engine, 'tree_digest', return_value=digest) as digest_call:
                report = engine.assess(source, prefix)
                digest_call.assert_called_once_with(prefix)
            row = next(row for row in report['patches'] if row['patch'] == self.name)
            self.assertEqual(row['status'], 'upstream-satisfied')
            self.assertFalse(any(row['status'] == 'compatible' for row in report['patches']))
            with patch.object(engine, 'tree_digest', return_value='different'):
                report = engine.assess(source, prefix)
            row = next(row for row in report['patches'] if row['patch'] == self.name)
            self.assertEqual(row['status'], 'needs-port')
            self.assertEqual(row['plannedDecision'], 'upstream-satisfied')

    def test_record_cli_resolves_sibling_in_isolated_python(self):
        # Match CI's -I invocation in a fresh process, without sys.path mutations
        # from other tests masking the sibling-import failure.
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / 'prefix'
            prefix.mkdir()
            (prefix / 'source-build.json').write_text(json.dumps({
                'sourceSha256': 'different-source', 'treeSha256': 'different-tree'}))
            result = subprocess.run([
                sys.executable, '-I', '-B', str(RUNTIME / 'lib/engine_patch_decisions.py'),
                '--record', '--prefix', str(prefix),
                '--evidence-out', str(Path(directory) / 'evidence.json'),
            ], cwd=directory, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Regression prefix differs from pinned source', result.stderr)
            self.assertNotIn('ModuleNotFoundError', result.stderr)
            self.assertFalse((Path(directory) / 'evidence.json').exists())

    def test_external_output_preserves_repository_and_failed_output(self):
        sys.path.insert(0, str(RUNTIME / 'lib'))
        import engine_source
        original = decisions.DECISIONS.read_bytes()
        output = self.document['decisions'][0]['evidence']['output']
        digest = self.document['decisions'][0]['evidence']['prefixTreeSha256']
        with tempfile.TemporaryDirectory() as directory:
            prefix = Path(directory) / 'prefix'
            prefix.mkdir()
            destination = Path(directory) / 'evidence.json'
            with self.assertRaisesRegex(ValueError,'outside the immutable prefix'):
                decisions.record(prefix,evidence_out=prefix/'evidence.json')
            self.assertFalse((prefix/'evidence.json').exists())
            (prefix / 'source-build.json').write_text(json.dumps({'sourceSha256':self.source,'treeSha256':digest}))
            run = subprocess.CompletedProcess([], 0, stdout=output, stderr='')
            with patch.object(engine_source, 'tree_digest', return_value=digest), patch.object(decisions.subprocess, 'run', return_value=run), patch.object(decisions.subprocess, 'check_output', return_value='v26.13.1\n'):
                document = decisions.record(prefix, evidence_out=destination)
            self.assertEqual(decisions.DECISIONS.read_bytes(), original)
            self.assertTrue(decisions.validate(document,self.source,prefix_digest=digest)[self.name]['verified'])
            saved = destination.read_bytes()
            for returncode, stdout, tree in ((1,output,digest),(0,output.replace('# skipped 0','# skipped 1'),digest),(0,output,'wrong-prefix')):
                run = subprocess.CompletedProcess([], returncode, stdout=stdout, stderr='fixture failure')
                with patch.object(engine_source,'tree_digest',return_value=tree), patch.object(decisions.subprocess,'run',return_value=run), patch.object(decisions.subprocess,'check_output',return_value='v26.13.1\n'):
                    with self.assertRaises(ValueError):
                        decisions.record(prefix,evidence_out=destination)
                self.assertEqual(destination.read_bytes(),saved)
                self.assertEqual(decisions.DECISIONS.read_bytes(),original)
            with patch.object(engine_source,'tree_digest',side_effect=[digest,'changed-during-test']), patch.object(decisions.subprocess,'run',return_value=subprocess.CompletedProcess([],0,stdout=output,stderr='')), patch.object(decisions.subprocess,'check_output',return_value='v26.13.1\n'):
                with self.assertRaisesRegex(ValueError,'changed the prefix'):
                    decisions.record(prefix,evidence_out=destination)
            self.assertEqual(destination.read_bytes(),saved)

    def test_assess_accepts_executed_document_and_pending_excludes_satisfied(self):
        sys.path.insert(0, str(RUNTIME / 'lib'))
        import engine_source
        document=copy.deepcopy(self.document)
        document['decisions'][0]['evidence']['prefixTreeSha256']='new-linux-tree'
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'package.json').write_text(json.dumps({'version':'0.2.3-alpha.2'}))
            with patch.object(engine_source,'tree_digest',return_value='new-linux-tree'):
                report=engine_source.assess(root,root,decisions_document=document)
            self.assertEqual(next(row for row in report['patches'] if row['patch']==self.name)['status'],'upstream-satisfied')
        self.assertEqual(engine_source.pending_patch_count({'patches':[{'status':s} for s in ['upstream-satisfied','replays-unpinned','needs-port']]}),1)


if __name__ == '__main__':
    unittest.main()
