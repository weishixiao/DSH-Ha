// Private alpha.2 browser Remote assembly generation (adapted from build.mjs
// browser()): the runner verified the pristine archive SHA and applied
// source.patch; this script verifies the patched TS identity, then generates
// the browser bundle with tsdown resolved from the SOURCE tree (single
// instance — avoids the dual-tsdown config mismatch).
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';

const [source, prefix, tools, outDir, stagedRemote] = process.argv.slice(2).map(value => path.resolve(value));
assert(source && prefix && tools && outDir && stagedRemote, 'source, prefix, tools, out and stagedRemote are required');

// Patched TS identity — FULL SHA-256 (frozen GEN-EVIDENCE manifest)
const PATCHED = {
  'packages/llm/llm/src/index.ts': '7f9a6880c9a80d97baa3317a0f84eecb20feefb5eabb23b425b86e1138a5b996',
  'packages/llm/llm/src/types.ts': '15edaa4272ca07e866fc4228a5b757e742cda5c554b22ce29f92a133520773a9',
  'packages/llm/llm-pi-ai/src/discovery.ts': '806b7139a98cac249d447265ac8875b4545a222c1b08a6fbab11a91b5d8db892',
};
for (const [rel, expected] of Object.entries(PATCHED)) {
  const digest = createHash('sha256').update(fs.readFileSync(path.join(source, rel))).digest('hex');
  assert.equal(digest, expected, `alpha.2 patched source identity mismatch: ${rel}`);
}
console.log('alpha.2 patched source identity verified');

// tsdown resolved from the source tree (single instance; the source parent's
// node_modules carries the merged build tools)
const require = createRequire(path.join(source, 'packages/api/remotes/package.json'));
const { build } = await import(pathToFileURL(require.resolve('tsdown')));
const { decoratorPlugin } = await import(pathToFileURL(require.resolve('@deepseek-ai/dsh-typert-generator/tsdown')));

const installed = path.join(prefix, 'node_modules/@deepseek-ai/dsh-api-remotes');
const pkg = path.join(source, 'packages/api/remotes');
fs.cpSync(path.join(installed, 'lib/types'), path.join(pkg, 'lib/types'), { recursive: true });
const input = fs.readFileSync(path.join(pkg, 'lib/types/client/index.js'), 'utf8');
const alias = {};
for (const [, specifier] of input.matchAll(/from '(@deepseek-ai\/[^']+\/remote)'/g)) {
  const name = specifier.slice(0, -'/remote'.length);
  const base = path.join(prefix, 'node_modules', name);
  const manifest = JSON.parse(fs.readFileSync(path.join(base, 'package.json'), 'utf8'));
  const exported = manifest.exports['./remote'];
  const relative = typeof exported === 'string' ? exported : exported.default;
  const target = path.join(source, manifest.repository.directory, relative);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.copyFileSync(name === '@deepseek-ai/dsh-llm'
    ? stagedRemote : path.join(base, relative), target);
  alias[specifier] = target;
}
const protocol = 'node_modules/@deepseek-ai/dsh-typert-protocol/lib/types/remote-info.js';
const target = path.join(source, 'packages/typert/protocol/lib/types/remote-info.js');
fs.mkdirSync(path.dirname(target), { recursive: true });
fs.copyFileSync(path.join(prefix, protocol), target);
alias['@deepseek-ai/dsh-typert-protocol/remote-info'] = target;
const preset = (await import(pathToFileURL(path.join(pkg, 'tsdown.config.ts')))).default;
const [config] = preset({ env: { DSH_BUILD_FACE: 'client' } });
fs.mkdirSync(outDir, { recursive: true });
await build({ ...config, cwd: pkg, config: false,
  inputOptions: { ...config.inputOptions, resolve: { ...config.inputOptions.resolve, alias } } });
fs.copyFileSync(path.join(pkg, 'lib/client.js'), path.join(outDir, 'remotes-client.js'));
console.log('browser client generated:', path.join(outDir, 'remotes-client.js'));
