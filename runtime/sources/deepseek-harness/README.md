# Upstream source candidate

This directory vendors the user-supplied DeepSeek Harness 0.2.3-alpha.2 source snapshot under MIT (Copyright 2026 DeepSeek). `source.json` records the real archive SHA-256, six ordered parts (each at most 8 MiB) with individual sizes and SHA-256 values, and the upstream pnpm lock SHA-256. Extraction verifies every part and the reconstructed archive before reading its contents. The unsplit archive is not tracked. The download contained no Git metadata; no upstream commit is claimed. The archive preserves workspace packages, native sources, build scripts, tests, snapshots, notices and licenses; `.git`, `node_modules`, Python caches and directory aliases are excluded. Tests and snapshots are inputs to upstream `build:check`. No upstream code modifications are included.

**The mobile runtime is still 0.2.2-rc.1. This candidate is not a completed mobile upgrade.** The old chain has 266 compiled-JavaScript patches. A Windows Node 26.13.1 build completed upstream `build:artifacts` (8 gates) and `build:check` (2 gates), followed by frozen-lock production deployment. In-memory replay against those artifacts found 155 unpinned replays and 111 patches needing porting (9 missing-file failures, 102 changed-hunk failures). This is patch applicability evidence only; it does not establish mobile behavior or replace per-target validation. `dsh-experimental-agent-team` moved to `dsh-agent-team`/`dsh-tool-agent-team`; `dsh-office-to-pdf` was replaced by the document/office-kit and tool-office packages. Existing compiled hunks and mobile adapters need individual review against the newly built artifacts. Static package presence does not prove behavior compatibility, and successful hunk replay does not create reviewed pins.

Build in a new directory with Node ^24.22.3 or >=26.13.1 and pnpm 11.28.5; Python >=3.12 is required for safe archive extraction. The build runs the upstream frozen install, build:artifacts, build:check and production deploy of upstream's explicit `dsh-python-runtime-closure`, then materializes the deployed CLI under `node_modules/@deepseek-ai/dsh` so rtbuild sees the expected npm prefix. CLI-only production deployment omits runtime seam peers such as dsh-fs and session-query; the explicit upstream closure includes them. The build runs 11 actual module-import smokes, including filesystem, session/JSONL/query, boot, command-line, tools pipeline, PTC executor and MCP. Upstream's deployment hook preserves its reviewed lifecycle allowlist, and lock integrity remains unchanged. Native dependencies belong to the build host and Node major: build with the same Node major as the target. Use a Linux x64 host for the x64 runtime, and Linux arm64 for arm64. A Windows build is useful for artifact/patch analysis but is rejected as an Android input.

```sh
python3 -I -B runtime/lib/engine_source.py build \
  --node /path/to/node --pnpm /path/to/pnpm.mjs \
  --metadata-commit "$(git rev-parse HEAD)" \
  --work /tmp/dsh-source-work --out /tmp/dsh-source-prefix
# Static package-migration assessment, without installing dependencies:
python3 -I -B runtime/lib/engine_source.py assess --out /tmp/dsh-compatibility.json
# Replay all old patches in memory against built files; does not record pins:
python3 -I -B runtime/lib/engine_source.py assess \
  --prefix /tmp/dsh-source-prefix --out /tmp/dsh-compatibility.json
```

Once each retained mobile patch has a reviewed new-version pin, Android can consume the immutable source prefix using the existing strict patch gate:

```sh
DSH_SOURCE_PREFIX=/tmp/dsh-source-prefix DSH_VERSION=0.2.3-alpha.2 \
  NODE_VERSION=26.13.1 runtime/build-runtime.sh x86_64
```

Until then, rtbuild stops at missing pins. Do not copy old pins, fabricate npm integrity, delete patches based only on upstream-looking code, or change the default version. OHOS/iOS composition still consumes its old exact npm lock. iOS additionally needs a NodeMobile framework satisfying the new Node floor; the currently pinned 24.22.1 framework is below it. Source host Node and device framework are separate inputs. A successful source build or desktop test does not establish phone behavior.

中文：这里保存有真实 SHA-256 与 MIT 来源的新版候选源码，并提供仓库/CI可直接使用的冻结依赖构建入口；这不是移动端已升级声明。旧移动补丁必须逐条适配、验证并重新记录 pins，iOS NodeMobile 版本也需满足新引擎要求。当前默认版本与已验证的旧移动链保留。
