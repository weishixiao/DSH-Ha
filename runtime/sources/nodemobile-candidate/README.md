# NodeMobile 24.22.3 candidate

This isolated candidate does not change the application's default NodeMobile framework, runtime version, engine patches or installation pins. It reconstructs a real Node 24.22.3 source tree; it does not relabel Node 24.22.1 or lower DSH's engine requirement.

Sources are Node.js v24.22.3 (MIT and bundled third-party notices) and fogtape/nodejs-mobile recipe commit `d4aedf536d035bf4eeab7a7a6e18b73d154d0ea5` (MIT; patch-level attribution retained). `source.json` contains their downloaded archive SHA-256 values. The recipe archive includes its LICENSE, NOTICE.md, all original patch headers/trailers, polywasm license and build scripts. Extraction preserves these files. No vendored upstream source is modified in this repository.

The fixed recipe originally targeted 24.22.1 and reconstructs from a complete Git checkout. Node's dist release tarball omits `.gitignore` and `.github` files required by the recipe, so it is not a valid input. The initial dist-archive replay and its 33599-file tree are invalid and superseded. This candidate now downloads the full tracked source at official v24.22.3 commit `e63cab040c09d43ceef8cb35508c40044614e906`; its actual archive SHA-256 is pinned. The required V8/libuv sources and licenses are present in that archive. All 20 patches were replayed with nonempty `git apply --stat` and `git apply --index` in a newly initialized independent repository. The source overlay's mobile patch version is explicitly advanced from 1 to 3; upstream `src/node_version.h` is unchanged. The corrected tree derives from 46555 complete Git archive files, executable/symlink modes, patched additions/deletions/modes and overlay. A full manifest comparison against Ubuntu run 46090724423 / artifact 15241321366 found exactly four blob differences in the first derivation: Python's tar data filter normalizes `../LICENSES/` and `../include/` symlink targets under `deps/v8/third_party/ittapi/ittapi-rs/` by removing the trailing slash, while Git's `.gitattributes` clean filter stores `vcbuild.bat` and `tools/msvs/find_python.cmd` with LF in the index despite CRLF worktree bytes. Modes and path sets were identical. After applying these exact derivation rules, all 46555 path/mode/OID entries match independently and the derived tree equals Ubuntu's `ac5acdaa0a758cd48944c49ed627c0087d29bdb8`; the Ubuntu tree is the fixed common target. Mac run 46092260700 had the same paths/modes but retained trailing slashes on exactly those two symlinks because its Python data filter behaves differently. Extraction now explicitly applies POSIX `normpath` to symlink targets after the data filter and rechecks containment, making their indexed bytes equal on both systems; hardlink handling remains unchanged. This derivation is not a native compilation verdict: POSIX preparation must independently reproduce `expectedTree` using Git's index before any framework build starts. Each patch is checked with `git apply --check --index` and recorded with its file-change summary. The gate never records its own observed hash as a replacement pin.

## Independent CI entrypoints

Use Python >=3.12 and Git. Preparation is Linux/macOS only, so symlinks and executable modes retain POSIX semantics. Both commands take the same workspace; preparation requires a new, nonexistent directory.

```sh
# Cheap Linux prepare-only job, before scheduling a Mac build:
python3 -I -B runtime/sources/nodemobile-candidate/build.py prepare --work "$RUNNER_TEMP/nodemobile"
# Output: $RUNNER_TEMP/nodemobile/prepared.json
# Full source: path recorded as prepared.json.source

# Optional expensive manually dispatched Apple Silicon macOS/Xcode job:
# Prepare again on that Mac; a Linux absolute source path is not portable.
python3 -I -B runtime/sources/nodemobile-candidate/build.py prepare --work "$RUNNER_TEMP/nodemobile"
python3 -I -B runtime/sources/nodemobile-candidate/build.py build --work "$RUNNER_TEMP/nodemobile"
```

The framework command requires `Darwin/arm64`, Xcode and a Python 3.12/3.13 environment with setuptools (gyp requirement). It forces `NODEJS_MOBILE_FLAVOR=full`, preserving SQLite, built-in TypeScript stripping and full ICU; lite omits features DSH uses. It builds arm64 device and arm64 simulator slices through the recipe's `tools/ios_framework_prepare.sh`. Output is `<prepared.json.source>/out_ios/NodeMobile.xcframework`; the upstream helper also copies headers under its iOS output. Preserve the generated source LICENSE and notices with the artifact. No Apple signing credential is required to prepare source. The first real full build started at 01:28:08 UTC and finished device static-library compilation at 03:28:16 (about 120 minutes), then cleaned and configured the simulator at 03:28:37. The 180-minute job was cancelled at 04:27:04 while simulator V8 compilation was still progressing; this was a timeout, not a reported compiler failure. The recipe builds both static-library sets before linking either framework, so that run produced no completed framework or XCFramework. The next CI budget is 360 minutes; this is a budget, not a completion-time promise. Native compilation keeps the upstream `make -j$(getconf _NPROCESSORS_ONLN)` setting; the actual CPU count was not printed in the cancelled run. The helper already supports separate `arm64` and `arm64-simulator` builds for a future matrix, but the current entry retains the verified sequential recipe and all full features.

`source-tree-manifest.json` is written before the final tree gate and contains only indexed paths, Git modes and object IDs; preserve it even on failure to compare source reconstruction without uploading source bytes. `prepared.json` records the exact recipe commit, Node version, source path, ordered patch names and observed tree. Missing or changed expected-tree is an error; failed patch application stops before overlay/tree acceptance. A successful framework compilation still needs simulator boot, real-device boot, fetch/undici, SQLite/Zstandard, Worker and N-API addon tests before integration into the app. Do not replace the default framework based solely on preparation or compilation.

```sh
python3 -I -B runtime/sources/nodemobile-candidate/test_candidate.py
```

中文：这套入口只构建独立候选。两份源码真实哈希、20 条移动补丁重放与整树 gate 都固定；先跑 Ubuntu prepare 验证 Git 整树，再手动触发昂贵的 macOS full framework 构建。不更换当前默认、不伪造版本、不跳过 expected-tree。当前 Windows 机器完成了源码下载/校验和 20/20 补丁重放；POSIX Git 整树与 macOS 编译结果由对应 CI 实测。
