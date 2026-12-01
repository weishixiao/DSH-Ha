# Provider headers alpha.2 reproducible CI recipe

The upstream source input is repository-owned `runtime/sources/deepseek-harness/source.json` plus its six named archive parts. The recipe checks each size/full SHA256 and the combined archive, extracts only regular files/directories, and applies repository `source.patch` through the strict parser. No Git metadata or operator source directory is needed.

The original rc.1 `generate.py`/`build.mjs` remain untouched by this small proposal. Their Git commit and dependency assumptions are not silently reused for alpha.2. New `prepare-ci.py` produces evidence only; it never edits runtime patch/pins/series.

## Frozen tools and runtime

`tools/package.json` and `tools/package-lock.json` are the complete reviewed lock (SHA256 `d5dae6417c25b9a6bb58c6fed2979f7932f77998d58141b306e5395a6c376771`). Install with npm ci --ignore-scripts, explicit public registry, isolated empty npm config and cache.

- @deepseek-ai/dsh-typert-generator 0.2.3-alpha.2: matches the alpha.2 source analyzer; rc.1 failed on the newer action-card type graph.
- TypeScript 6.0.3, tsdown 0.22.2, rolldown 1.1.1, lightningcss 1.33.0.
- Deterministic receipt supports exact Node 24.22.3 or 26.13.1. CI uses existing 26.13.1 pin. Changing tools/source/node requires reviewed output hashes, not a wildcard acceptance.

`prepare-ci.py --repo ABS_REPO --prefix ABS_PRISTINE_ALPHA2_PREFIX --node ABS_NODE --npm-cli ABS_NPM_CLI --work ABS_FRESH_EXTERNAL_WORK` creates two independently extracted/patched source trees with ordinary full dependency copies (no junction/hardlink). Each runs actual WorkspaceTypertGenerator and a single source-resolved tsdown browser build. Four Typert outputs (including unchanged host.d.ts) and browser bytes must match both reproductions and frozen reviewed hashes.

All generation argv/cwd/exit and raw stdout/stderr are retained. The resulting `generation-receipt.json` uses work-relative paths and binds source manifest/patch/lock, Node, tool lock/versions, outputs, source type inputs and evidence bytes. Prefix before/after full fingerprint must remain unchanged. It contains no credential, user source path or executable shell fragment. The consumer never executes receipt commands.

`validate-ci.py` rechecks receipt files read-only and delegates to the existing reviewed 12-test gate using computed absolute paths. This solves portability without teaching workflow about any developer workspace.

## Minimal workflow wiring (proposed, not yet installed)

After the existing Linux job prepares a pristine alpha.2 lock prefix (provider applies to the lock composition, not arbitrary source-build output):

```sh
repo="$GITHUB_WORKSPACE"
node="$(command -v node)"
npm_cli="$(node -p 'require.resolve("npm/bin/npm-cli.js")')" # alternatively resolve from setup-node's npm executable installation
python3 -B runtime/provider-discovery/prepare-ci.py \
  --repo "$repo" --prefix "$RUNNER_TEMP/lock-prefix" \
  --node "$node" --npm-cli "$npm_cli" --work "$RUNNER_TEMP/provider-generation"
python3 -B runtime/provider-discovery/validate-ci.py \
  --repo "$repo" --prefix "$RUNNER_TEMP/lock-prefix" --node "$node" \
  --receipt "$RUNNER_TEMP/provider-generation/generation-receipt.json" \
  --report "$RUNNER_TEMP/provider-behavior.json" --work-dir "$RUNNER_TEMP/provider-behavior-work"
```

Use an npm CLI absolute path that setup-node actually supplies; the final workflow can resolve it via `realpath "$(command -v npm)"` on Linux. Do not assume npm is require-resolvable as a project dependency.

Add `runtime/provider-discovery/**` to engine workflow path filter and upload generation receipt/logs + behavior report with the already pinned upload action, `if: always()`. Provider gate step must fail normally, not continue-on-error. Do not embed any E:\\ path.

## Receipt schema 2 hardening

Both `repro-a/out` and `repro-b/out` five actual files are bound and rehashed by the consumer against `outputs`, separately from compatibility copies. The consumer requires the actual behavior prefix fingerprint to equal the generating prefix fingerprint before and after behavior; this source binding is appended to the behavior report with receipt, Node and npm CLI SHA. Recipe/common-helper files and actual Node/npm CLI bytes are snapshotted before and after generation. Every merged source-parent dependency byte is bound, not only the five top-level tools. npm uses distinct empty user/global configs and explicit `--include=optional` so Linux rolldown/lightningcss optional native packages remain installed.

## Evidence status

The recipe is wired into the engine-source workflow using an independent lock prefix. Nine archive/receipt logic tests and both generator syntax checks passed after adoption. A formal fresh Windows/Node26.13.1 preparation completed both reproductions and emitted a schema-2 receipt; the consumer returned exit 0 with baseline 3 pass/9 expected failures and fixed 12 pass/0 failures, zero skips, unchanged inputs/prefix, and a matching generationReceiptBinding. Recovered and schema-1 receipts are rejected. The Linux workflow and its optional native tool packages still require an actual CI run; Windows integration is not Linux or mobile runtime proof. Repository changes alter receipt identity, so old private receipts are not reusable for the adopted checkout.
