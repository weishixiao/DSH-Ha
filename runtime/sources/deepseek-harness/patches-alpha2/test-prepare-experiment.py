"""Unit proof for prepare-experiment.py against the REAL repo lock format.

Mocks npm ci / node / npm / native HTTP and runs the script's main() against
the actual runtime/locks/dsh-0.2.3-alpha.2 inputs, catching KeyError-class
shape bugs (the lock package.json has dependencies, no top-level version).
No network, no npm, no shared prefix writes. CI-portable: the repo root is
derived from this file's location and the patched module is a fixture.
"""
import importlib.util, json, pathlib, sys, tempfile, unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[3]
SCRIPT = HERE / 'prepare-experiment.py'
FIXTURE_MODULE = '// fixture module line one\n// fixture module line two\n'


def fake_native_tarball():
    import io, tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as tf:
        for name, data in (('package/package.json', b'{"name":"x"}'),
                           ('package/flock.node', b'\x00binary')):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class PrepareExperimentTest(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('pe', SCRIPT)
        self.pe = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.pe)
        self.work = pathlib.Path(tempfile.mkdtemp(prefix='exp-unit-'))
        self.report = self.work / 'report.json'

    def _fake_npm(self, side, with_native=True):
        def run(cmd, **kwargs):
            prefix = self.work / ('lock-prefix-e-' + side)
            (prefix / 'node_modules/@deepseek-ai/dsh').mkdir(parents=True, exist_ok=True)
            (prefix / 'node_modules/@deepseek-ai/dsh/package.json').write_text(
                '{"version": "0.2.3-alpha.2"}', encoding='utf-8')
            if side == 'patched':
                target = prefix / 'node_modules/@deepseek-ai/dsh-subagent/lib'
                target.mkdir(parents=True, exist_ok=True)
                (target / 'index.js').write_text(FIXTURE_MODULE, encoding='utf-8')
            if with_native:
                native = prefix / 'node_modules/@deepseek-ai/node-addon-system-linux-x64'
                native.mkdir(parents=True, exist_ok=True)
                (native / 'package.json').write_text('{"name":"x"}', encoding='utf-8')
            return mock.Mock(returncode=0, stdout='', stderr='')
        return run

    def _run(self, side, patch=None):
        argv = ['prepare-experiment.py',
                '--lock-dir', str(REPO / 'runtime/locks/dsh-0.2.3-alpha.2'),
                '--work', str(self.work), '--side', side,
                '--report', str(self.report)]
        if patch is not None:
            argv += ['--patch', str(patch)]
        with mock.patch.object(sys, 'argv', argv), \
                mock.patch.object(self.pe.subprocess, 'run', side_effect=self._fake_npm(side)), \
                mock.patch.object(self.pe.subprocess, 'check_output',
                                 side_effect=lambda *a, **k: 'v24.22.3\n' if '--version' in a[0] else '11.9.0\n'), \
                mock.patch.object(self.pe.platform, 'system', return_value='Linux'), \
                mock.patch.object(self.pe.platform, 'machine', return_value='x86_64'):
            try:
                return self.pe.main()
            except SystemExit as exc:
                self.fail('prepare-experiment exited: %s' % exc)

    def test_pristine_builds_from_real_lock_format(self):
        self.assertEqual(self._run('pristine'), 0)
        report = json.loads(self.report.read_text(encoding='utf-8'))
        self.assertEqual(report['lockVersion'], '0.2.3-alpha.2')
        self.assertEqual(report['installedDshVersion'], '0.2.3-alpha.2')
        self.assertEqual(report['platform']['cpu'], 'x64')
        self.assertIn(report['native']['provisioned'], (True, False))
        self.assertEqual(report['targetModule'], None)

    def test_patched_applies_only_target_module(self):
        patch = self.work / 'fixture-patch.diff'
        patch.write_text('--- a/node_modules/@deepseek-ai/dsh-subagent/lib/index.js\n'
                        '+++ b/node_modules/@deepseek-ai/dsh-subagent/lib/index.js\n'
                        '@@ -1,2 +1,3 @@\n'
                        ' // fixture module line one\n'
                        '+// patched line\n'
                        ' // fixture module line two\n', encoding='utf-8')
        self.assertEqual(self._run('patched', patch), 0)
        report = json.loads(self.report.read_text(encoding='utf-8'))
        self.assertEqual(report['targetModule']['path'],
                         'node_modules/@deepseek-ai/dsh-subagent/lib/index.js')
        patched = (self.work / 'lock-prefix-e-patched' / report['targetModule']['path']).read_text(encoding='utf-8')
        self.assertIn('// patched line', patched, 'the candidate patch applied to the target module only')

    def test_rejects_out_of_scope_patch(self):
        bad = self.work / 'bad.diff'
        bad.write_text('--- a/node_modules/@deepseek-ai/dsh-llm/lib/index.js\n'
                      '+++ b/node_modules/@deepseek-ai/dsh-llm/lib/index.js\n'
                      '@@ -1,1 +1,1 @@\n'
                      '-x\n+y\n', encoding='utf-8')
        with mock.patch.object(sys, 'argv', ['prepare-experiment.py',
                '--lock-dir', str(REPO / 'runtime/locks/dsh-0.2.3-alpha.2'),
                '--work', str(self.work), '--side', 'patched',
                '--patch', str(bad),
                '--report', str(self.report)]), \
                mock.patch.object(self.pe.subprocess, 'run', side_effect=self._fake_npm('patched')), \
                mock.patch.object(self.pe.subprocess, 'check_output',
                                 side_effect=lambda *a, **k: 'v24.22.3\n'), \
                mock.patch.object(self.pe.platform, 'system', return_value='Linux'), \
                mock.patch.object(self.pe.platform, 'machine', return_value='x86_64'):
            with self.assertRaises(SystemExit) as ctx:
                self.pe.main()
        self.assertIn('must target exactly', str(ctx.exception))

    def test_integrity_mismatch_fails_closed(self):
        prefix = self.work / 'lock-prefix-e-pristine'
        native_dir = prefix / 'node_modules/@deepseek-ai/node-addon-system-linux-x64'
        if native_dir.exists():
            import shutil
            shutil.rmtree(native_dir)
        garbage = b'not-a-tarball'
        from unittest.mock import MagicMock
        response = MagicMock()
        response.read.return_value = garbage
        response.__enter__.return_value = response
        with mock.patch.object(sys, 'argv', ['prepare-experiment.py',
                '--lock-dir', str(REPO / 'runtime/locks/dsh-0.2.3-alpha.2'),
                '--work', str(self.work), '--side', 'pristine',
                '--report', str(self.report)]), \
                mock.patch.object(self.pe.subprocess, 'run', side_effect=self._fake_npm('pristine', with_native=False)), \
                mock.patch.object(self.pe.subprocess, 'check_output',
                                 side_effect=lambda *a, **k: 'v24.22.3\n'), \
                mock.patch.object(self.pe.platform, 'system', return_value='Linux'), \
                mock.patch.object(self.pe.platform, 'machine', return_value='x86_64'), \
                mock.patch.object(self.pe.urllib.request, 'urlopen', return_value=response):
            with self.assertRaises(SystemExit) as ctx:
                self.pe.main()
        self.assertIn('integrity differs', str(ctx.exception))


if __name__ == '__main__':
    unittest.main(verbosity=2)
