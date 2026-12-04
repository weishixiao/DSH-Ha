#!/usr/bin/env python3
"""Exercise the exact prepare-engine input validator without running native builds."""
import io
import json
import hashlib
from pathlib import Path
import sys
import unittest
import zipfile
import plistlib
import tempfile
from unittest.mock import patch

SCRIPT = Path(__file__).with_name('prepare-engine.sh').read_text()
CODE = SCRIPT.split("<<'PY_RUNTIME_INPUT'\n", 1)[1].split('\nPY_RUNTIME_INPUT', 1)[0]
namespace = {'__name__': 'prepare_input_test'}
exec(compile(CODE, 'prepare-engine.sh:PY_RUNTIME_INPUT', 'exec'), namespace)


class PrepareEngineInput(unittest.TestCase):
    def fixture(self, files, **identity):
        rows = [{'path': name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
                for name, data in sorted(files.items())]
        manifest = dict(schema=1, dshVersion='0.2.3-alpha.2', nodeVersion='24.22.3',
                        runtimeVersion='ios-5ba82383d68dfbfad71325c7', files=rows)
        manifest.update(identity)
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as archive:
            archive.writestr('manifest.json', json.dumps(manifest))
            for name, content in sorted(files.items()):
                archive.writestr('files/' + name, content)
        data.seek(0)
        return zipfile.ZipFile(data)

    def test_old_identity_is_rejected(self):
        with self.fixture({'file': b'ok'}, nodeVersion='24.22.1') as archive:
            with self.assertRaisesRegex(ValueError, 'identity'):
                namespace['validate_members'](archive)

    def test_path_traversal_is_rejected(self):
        with self.fixture({'../escape': b'ok'}) as archive:
            with self.assertRaisesRegex(ValueError, 'invalid payload path'):
                namespace['validate_members'](archive)

    def test_duplicate_member_is_rejected(self):
        with self.fixture({'file': b'ok'}) as archive:
            # A duplicate index member is independently detected before manifest processing.
            archive.filelist.append(archive.filelist[-1])
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                namespace['validate_members'](archive)

    def test_payload_hash_mismatch_is_rejected(self):
        with self.fixture({'file': b'ok'}) as archive:
            original = archive.read
            def tampered(name):
                if getattr(name, 'filename', name) == 'files/file':
                    return b'changed'
                return original(name)
            archive.read = tampered
            with self.assertRaisesRegex(ValueError, 'payload hash/size'):
                namespace['validate_members'](archive)

    def test_unreviewed_sha_is_rejected_before_open(self):
        with self.assertRaisesRegex(ValueError, 'not the reviewed artifact'):
            namespace['verify_runtime']('missing.zip', '0' * 64)

    def test_header_version_and_framework_metadata(self):
        code = SCRIPT.split("<<'PY_HEADERS'\n", 1)[1].split('\nPY_HEADERS', 1)[0]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            header = root / 'include/node/node_version.h'
            header.parent.mkdir(parents=True)
            framework = root / 'NodeMobile.xcframework'
            libraries = []
            for identifier in ('ios-arm64', 'ios-arm64-simulator'):
                binary = framework / identifier / 'NodeMobile.framework/NodeMobile'
                binary.parent.mkdir(parents=True)
                binary.write_bytes(b'fixture identity, not native execution')
                libraries.append({'LibraryIdentifier': identifier})
            (framework / 'Info.plist').write_bytes(plistlib.dumps({'AvailableLibraries': libraries}))
            header.write_text('#define NODE_MAJOR_VERSION 24\n#define NODE_MINOR_VERSION 22\n#define NODE_PATCH_VERSION 3\n')
            with patch.object(sys, 'argv', ['headers', str(header)]):
                exec(compile(code, 'prepare-engine.sh:PY_HEADERS', 'exec'), {})
            header.write_text(header.read_text().replace('PATCH_VERSION 3', 'PATCH_VERSION 1'))
            with patch.object(sys, 'argv', ['headers', str(header)]):
                with self.assertRaisesRegex(SystemExit, 'header version differs'):
                    exec(compile(code, 'prepare-engine.sh:PY_HEADERS', 'exec'), {})

    def test_real_reviewed_zip(self):
        if not REAL_ZIP:
            self.skipTest('pass --runtime-zip for real artifact verification')
        namespace['verify_runtime'](REAL_ZIP, '16c453f505f32d3b8e5cafd153bb0ab98b9e51e581ff1508b676b1418fbc71b3')


REAL_ZIP = None
if __name__ == '__main__':
    if '--runtime-zip' in sys.argv:
        index = sys.argv.index('--runtime-zip')
        REAL_ZIP = sys.argv[index + 1]
        del sys.argv[index:index + 2]
    unittest.main()
