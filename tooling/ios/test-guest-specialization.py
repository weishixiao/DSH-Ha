#!/usr/bin/env python3
"""Exact versioned guest consumer seams and command initialization ordering."""
import importlib.util
import os
from pathlib import Path
import subprocess
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('guest_specializer', HERE / 'guest-specialization.py')
guest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guest)

SEARCH = 'node_modules/@deepseek-ai/dsh-tool-fs-search/lib/index.js'
LOCAL = 'node_modules/@deepseek-ai/dsh-fs-local/lib/index.js'


class GuestSpecialization(unittest.TestCase):
    def test_alpha2_imports_are_exact_and_legacy_mapping_is_preserved(self):
        legacy = guest.edits_for_manifest({'dshVersion': '0.2.2-rc.1'})
        alpha = guest.edits_for_manifest({'dshVersion': '0.2.3-alpha.2'})
        self.assertEqual(legacy, guest.EDITS)
        imports = {
            LOCAL: ('import { FileSystem, FsError, FsTargetKey, FsVersion } from "@deepseek-ai/dsh-fs";',
                    'import { FileSystem, FsError, fsErrorFromErrno } from "@deepseek-ai/dsh-fs";'),
            SEARCH: ('import { isAbsolute, join, parse, relative, sep } from "node:path";',
                     'import { isAbsolute, relative, sep } from "node:path";'),
        }
        helper = ("\nconst guestFilePath = (...args) => globalThis[Symbol.for('dsh.go.ios.guest.owner')]?.filePath?.(...args) ?? args[0];").encode()
        for name, versions in imports.items():
            for selected, source in zip((legacy, alpha), versions):
                with self.subTest(name=name, source=source):
                    first = {name: (selected[name][0],)}
                    self.assertEqual(guest.specialize(name, source.encode(), first), source.encode() + helper)
                    for bad in (b'', source.encode() * 2, b'import unknown;'):
                        with self.assertRaisesRegex(ValueError, 'iOS guest input differs'):
                            guest.specialize(name, bad, first)
            with self.assertRaisesRegex(ValueError, 'iOS guest input differs'):
                guest.specialize(name, versions[0].encode(), {name: (alpha[name][0],)})

    def test_alpha2_maps_path_after_initialization_before_prepare(self):
        alpha = guest.edits_for_manifest({'dshVersion': '0.2.3-alpha.2'})
        source = ('import { isAbsolute, relative, sep } from "node:path";\n'
                  'async function run(ctx, exec, argv, workspaceRoot) {\n'
                  '\t\t\tif (typeof ctx.subprocess.prepare !== "function") throw Object.assign(new Error("iOS 搜索需要提供受限执行票据的 subprocess 后端"), { code: "ERR_OHOS_CONFINEMENT_UNAVAILABLE" });\n'
                  '\t\t\tconst executable = await resolveRgPath();\n'
                  '\t\t\tlet command = [executable, "--no-config", ...argv];\n'
                  '\t\t\tcommand = await ctx.subprocess.prepare(command, { mode: "read-only", workspaceRoot }, exec.signal);\n'
                  '\t\t\treturn command;\n}\n').encode()
        result = guest.specialize(SEARCH, source, alpha)
        self.assertLess(result.index(b'let command ='), result.index(b'command.at(-2)'))
        self.assertLess(result.index(b'guestFilePath(command.at(-1)'), result.index(b'command = await'))
        self.assertEqual(result.count(b'ERR_OHOS_CONFINEMENT_UNAVAILABLE'), 1)
        self.assertEqual(result.count(b'command = await ctx.subprocess.prepare'), 1)
        self.assertIn(b'let command = [executable, "--no-config", ...argv];', result)
        node = os.environ.get('DSH_IOS_TEST_NODE')
        if node:
            harness = (result.decode() + '''
import assert from 'node:assert/strict';
const resolveRgPath = async () => '/dsh-go/ohos/bin/rg';
const calls = [];
globalThis[Symbol.for('dsh.go.ios.guest.owner')] = {
  filePath(path, options, subprocess) {
    assert.equal(path, '/workspace/file');
    assert.equal(options.iosGuestWorkspaceRoot, '/workspace');
    assert.equal(subprocess, ctx.subprocess);
    return '/host/workspace/file';
  },
};
const ctx = { subprocess: { async prepare(command, policy, signal) {
  calls.push([...command]);
  assert.deepEqual(policy, { mode: 'read-only', workspaceRoot: '/workspace' });
  assert.equal(signal, exec.signal);
  return command;
} } };
const exec = { agent: {}, signal: new AbortController().signal };
const argv = ['--glob', '/looks/like/path', '--', '/workspace/file'];
await run(ctx, exec, argv, '/workspace');
assert.deepEqual(calls, [['/dsh-go/ohos/bin/rg', '--no-config', '--glob', '/looks/like/path', '--', '/host/workspace/file']]);
assert.deepEqual(argv, ['--glob', '/looks/like/path', '--', '/workspace/file']);
''')
            subprocess.run([node, '--input-type=module', '-'], input=harness,
                           text=True, check=True)
        before = b'\t\t\tcommand = await ctx.subprocess.prepare(command, { mode: "read-only", workspaceRoot }, exec.signal);'
        for bad in (source.replace(before, b''), source + before):
            with self.assertRaisesRegex(ValueError, 'iOS guest input differs'):
                guest.specialize(SEARCH, bad, alpha)


if __name__ == '__main__':
    unittest.main()
