// Source-level generation: the runner verified the pristine archive SHA and
// applied source.patch; this script verifies the PATCHED TS inputs by FULL
// SHA-256 (frozen manifest), then runs WorkspaceTypertGenerator +
// writePackageArtifacts for host/remote output.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';

const [source, tools, outDir] = process.argv.slice(2).map(value => path.resolve(value));
assert(source && tools && outDir, 'source, tools and out are required');

// Full-SHA identity of the patched TS inputs (frozen from the verified
// archive + re-anchored source.patch application)
const PATCHED_FULL = {
  'packages/llm/llm/src/index.ts': '7f9a6880c9a80d97baa3317a0f84eecb20feefb5eabb23b425b86e1138a5b996',
  'packages/llm/llm/src/types.ts': '15edaa4272ca07e866fc4228a5b757e742cda5c554b22ce29f92a133520773a9',
  'packages/llm/llm-pi-ai/src/discovery.ts': '806b7139a98cac249d447265ac8875b4545a222c1b08a6fbab11a91b5d8db892',
};
for (const [rel, expected] of Object.entries(PATCHED_FULL)) {
  const digest = createHash('sha256').update(fs.readFileSync(path.join(source, rel))).digest('hex');
  assert.equal(digest, expected, `patched TS identity mismatch: ${rel}`);
}
console.log('patched TS inputs verified by FULL SHA-256');

const require = createRequire(path.join(tools, 'package.json'));
const { WorkspaceTypertGenerator, writePackageArtifacts } = await import(
  pathToFileURL(require.resolve('@deepseek-ai/dsh-typert-generator')));

const llm = path.join(source, 'packages/llm/llm');
fs.mkdirSync(outDir, { recursive: true });
const artifacts = new WorkspaceTypertGenerator(source, { checkDiagnostics: false, rejectBuildOutputs: true })
  .generate(['@deepseek-ai/dsh-llm'], ['host']);
writePackageArtifacts(llm, artifacts);
for (const file of ['typert.host.js', 'typert.host.d.ts', 'typert.remote-client.js', 'typert.remote-client.d.ts']) {
  fs.copyFileSync(path.join(llm, 'lib', file), path.join(outDir, file));
  console.log('generated:', file);
}
console.log('source generation complete:', outDir);
