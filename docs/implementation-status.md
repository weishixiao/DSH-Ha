# 实现与交付状态 / Implementation status

本页用于区分已经产出的 App、默认引擎与仍在验证的升级候选。核对基线：仓库提交 `8ea3fb08176e640d503b95a2b503cceb6cd401d8` 的源码及当前候选验证文件。CI 运行状态会继续变化，以下链接保留对应构建的实际证据，不把运行中任务记为成功。

## 已交付的 iOS 包

已下载并检查的未签名 IPA 来自提交 `5badb5abd1557ac145ee30c3b427e7d522b157a9`，不是当前新版引擎候选的部署包。

- [iOS compile run 46088102835](https://github.com/weishixiao/DSH-Ha/actions/runs/46088102835)：已成功。
- 本地交付文件：[DSH-Ha-unsigned.ipa](<E:/default-workspace/deliverables/5badb5a/ipa/DSH-Ha-unsigned.ipa>)，大小 `129050979` 字节。
- [下载后验证记录](<E:/default-workspace/deliverables/5badb5a/verification.json>)：主应用、ShareExtension、CompanionWidget 显示名均为 `DSH-Ha`；主应用 bundle ID 为 `io.github.weishixiao.dshha`，扩展沿用该前缀。
- SHA-256：`14382af16d6c1264153d384cab3bb4e165077f6198cbdbf15d423fd2aa39823f`。

这是未签名产物。编译、archive 内容检查及模拟器结果不等于目标 iOS 17.1 jailbreak 设备已经完成安装、运行、后台行为或 helper 联调。独立 rootless helper DEB 是另一份构建产物，安装模板仍需要目标 bootstrap 的实际路径、配对与签名/信任配置；不宣称 relaxin/RootHide 真机兼容性已验证。

## 默认引擎与新版源码候选

| 项目 | 当前事实 | 证据 |
|---|---|---|
| Android 默认引擎 | `0.2.2-rc.1`，Node `24.22.1` | [build-runtime.sh](../runtime/build-runtime.sh) 默认值 |
| OHOS / iOS 共享组成输入 | `0.2.2-rc.1`，Node `24.22.1` | [composition.json](../runtime/ohos/package/composition.json) |
| iOS 默认设备 framework | NodeMobile `24.22.1-0` | [prepare-engine.sh](../tooling/ios/prepare-engine.sh) 固定 URL 和 SHA |
| 已保存新版源码 | `0.2.3-alpha.2`，MIT，六片源码归档及逐片摘要 | [source.json](../runtime/sources/deepseek-harness/source.json) |
| 新版 Node 要求 | `^24.22.3 || >=26.13.1`，pnpm `11.28.5` | 同上；旧 NodeMobile 设备 framework 低于要求 |
| 新版默认移动端 pins | 尚未登记 `0.2.3-alpha.2` | [pins.json](../runtime/patches/pins.json) 仍保持原版本严格校验 |

新版源码整体 SHA-256 为 `502aef27d684159e33a7c8c75a7815942a26ab64f375d0d164e6a28a01c2496f`。用户提供的源码没有上游 Git metadata，因此没有伪造上游提交号；构建 metadata 使用包含它的产品仓库真实提交。

[Engine source build run 46109798766](https://github.com/weishixiao/DSH-Ha/actions/runs/46109798766) 已成功完成独立 Linux 源码构建。它执行冻结依赖安装、上游 artifacts/check、完整运行时 closure 部署及 import smoke，上传 Linux x64 prefix 与兼容性报告。较新的 [run 46110958183](https://github.com/weishixiao/DSH-Ha/actions/runs/46110958183) 也已通过。源码构建成功没有把新版装进默认 IPA，也没有替代移动补丁和真机验证。

退役证据记录本身曾有一个真实缺陷：`engine_source.py build` 用 `python3 -I` 调用 [engine_patch_decisions.py](../runtime/lib/engine_patch_decisions.py) 的 `record()`，而 `-I` 会把该脚本目录移出 `sys.path`，脚本内的 `import engine_source` 因此抛 `ModuleNotFoundError`，导致 [run 46112815186](https://github.com/weishixiao/DSH-Ha/actions/runs/46112815186) 的 “Build and export the frozen upstream source” 失败。该模块改为按路径显式加载同目录的 `engine_source.py`，并在 [test_engine_patch_decisions.py](../runtime/tests/test_engine_patch_decisions.py) 增加了在全新 `-I` 进程里跑 CLI 的测试；`engine-source.yml` 的 paths 过滤同时补上了这个模块，避免改动它时不重跑受影响的构建。[run 46119821959](https://github.com/weishixiao/DSH-Ha/actions/runs/46119821959) 已全绿，说明该步骤在这次 CI 里真实通过（记录的是机器输出，不是手写结论）。

## 补丁与平台验证矩阵

下表从实际 Linux `mobile-compatibility.json` 与当前 `pins.json.targetSets` 交叉计数。`replays-unpinned` 只表示旧补丁在该构建产物上能重放，尚未成为审核过的新版本 pins；`needs-port` 表示仍需要移植。数量对应这份原始报告，不随着候选文件出现而静默扣减。

| 目标集合 | 旧补丁数 | 可重放但未登记 pins | 需要移植 |
|---|---:|---:|---:|
| Android | 229 | 145 | 84 |
| OHOS 共享组成链 | 266 | 155 | 110 |
| iOS | 消费上述共享组成链后另作 iOS 特化 | 不存在单独已验收的新版本 iOS pins 集合 | 另需 iOS 原生接口及 framework 验证 |

OHOS 行的数字是本页编写时用 `python3 -I runtime/lib/engine_source.py assess --prefix <alpha.2 prefix>` 对着当前 prefix 重新测的（`replays-unpinned` 155 / `needs-port` 110 / `upstream-satisfied` 1，合计 266）。旧的 111 把已被 `fs-parent-kind` 决策覆盖的那 1 项也算进“需要移植”，所以这里降到 110，并把该项记在下面。

已复核的分类来源为 [Linux 兼容性报告](<E:/default-workspace/artifacts/engine-compat-linux/mobile-compatibility.json>)。当前 [上游已满足决策](../runtime/sources/deepseek-harness/mobile-patch-decisions.json) 有 **1 项**：`fs-parent-kind`，记录原回归 12 项通过、无跳过，并绑定源码、补丁、测试及 prefix 摘要；这与候选移植数分别统计。

[候选集合](../runtime/sources/deepseek-harness/patches-alpha2/candidate-set.json) 当前列出 **7 份**移植补丁：4 份 JSONL、atomic claim、session membership、phone caller。它们仍是独立候选，不在默认补丁链中。已有单项验证记录的覆盖面不同：仓库内 atomic 验证 JSON 仍是 Windows 的 `linux-validation-pending` 记录，但较新的 [Linux run 46109019424 / job 140868144888](https://github.com/weishixiao/DSH-Ha/actions/runs/46109019424/job/140868144888) 已实际通过 6 项确定性边界测试和 7 项原回归，均无跳过；[日志](<E:/default-workspace/ci-logs/atomic-linux-success.log>) 的输出标记 `platform: linux`、`candidate-validated`。不手填旧 JSON 冒充该 Linux 记录。phone caller 记录的是 Android managed-stdio；集合还声明独立 iOS API 检查。不能将单项通过汇总成 Android、OHOS、iOS 全平台已经通过。[联合验证记录](../runtime/sources/deepseek-harness/patches-alpha2/candidate-set.validation.json) 在 Windows 同一候选 prefix 上，5 个可验证组共 36 项检查全部通过且无跳过；另一个需 Linux 的 atomic 原回归组实际为 4 pass、1 fail、2 skipped，标记 pending，未计入这 36 项通过。后续 [Linux 联合运行 46112057619](https://github.com/weishixiao/DSH-Ha/actions/runs/46112057619) 已成功：Node 26.13.1 上 6 组共 43 项全部通过、零跳过，包括原 atomic 7 项。机器证据保存在该运行的 `engine-source-joint-candidates` artifact（ID `15249843620`）。这些结果仍不等于 iOS 原生平台或默认组成链已经切换成功。

## iOS 新引擎仍需核对的适配面

当前 7 份共享稳定性候选不覆盖完整 iOS 运行时。定点源码核对至少涉及以下 10 类接缝；这不是“还剩 10 个补丁”的计数，也不是已经通过的清单：

1. 启动、平台标识和 preload 顺序：[preload.mjs](../runtime/ohos/preload.mjs)；iOS 当前有意报告 `openharmony` 以走共享分支。
2. 原生 addon loader：两项固定 framework 路径及 NodeMobile 头文件/ABI，见 [iOS specialization](../tooling/ios/specialize-runtime.py)。
3. JSONL、atomic publication 与运行时锁：当前 main-thread publication 合同和最终补丁链。
4. 虚拟进程、文件系统与 rg 搜索：[process 实现](../runtime/ohos/process/index.mjs) 及 workspace/confinement 路由。
5. 网络 preload、代理、fetch 与 provider streaming：[network bootstrap](../runtime/ohos/net/bootstrap.mjs) 仍严格要求 DSH `0.2.2-rc.1` 和 Undici `8.11.2`。
6. 附件、原子发布与 ImageIO：[ios-sharp shim](../runtime/ios/image/ios-sharp.cjs) 和 specialization 的精确文本/图像门禁。
7. composition/profile、import closure 与 capabilities：[compose-runtime.py](../runtime/ohos/package/compose-runtime.py) 仍验证旧 npm lock 和旧版本所有最终 pins。
8. 生命周期、Worker 环境与可选 guest：[worker-env.mjs](../runtime/ios/process/worker-env.mjs) 及 iOS guest overrides。
9. 不支持的原生能力说明：Office、SenseVoice、插件管理等；specialization 仍引用新版已移除的 `dsh-office-to-pdf` 路径，需要按新包结构重新适配。
10. bridge 会话删除及 phone owner/caller：[phone bridge](../runtime/ios/phone/bridge.mjs) 的运行代、session/call 绑定；现有 Android managed-stdio phone caller 验证不等于 iOS native 覆盖。

这些源码仍属于旧默认组合的契约。尚未生成通过上述接缝验证的 alpha.2 iOS `runtime.zip`，不能仅以新版源码可构建或 NodeMobile framework 产出代替运行时组成与整包回归。

为让这份适配清单可机器核对，[check-ios-seams.py](../runtime/sources/deepseek-harness/patches-alpha2/check-ios-seams.py) 读取 [specialize-runtime.py](../tooling/ios/specialize-runtime.py) 的 `DIAGNOSTIC_EDITS`、`ATTACHMENT_EDITS`、`ACTIVITY_EDITS` 与 preload 锚点，逐条统计目标文件里的出现次数，区分 `missing-target` / `stale-anchor` / `ambiguous-anchor`。它只读、不改默认 pins，测试在 [test_ios_seams.py](../runtime/tests/test_ios_seams.py)（4 项，含全新 `-I` 进程 CLI）。对本地 alpha.2 Linux prefix 的初步运行结果是 42 条命中、21 条锚点已不在、2 个目标文件缺失（`dsh-office-to-pdf` 已在上游移除、`@dsh-go/ohos-native` 由本仓库生成）；**注意**这是在**未打 OH 补丁的源码 prefix** 上跑的结果，OH 补丁本身才会引入这些 HarmonyOS 文案，因此它是待移植清单，不是“源码已损坏”的结论，正式判定要在 OH 组成后的树上跑。

组成侧的阻断同样被做成了检查：[check-composition-inputs.py](../runtime/sources/deepseek-harness/patches-alpha2/check-composition-inputs.py) 读 `composition.json`、`runtime/locks/`、`pins.json` 和 prefix 自身，列出仍绑定旧版本的输入（测试 [test_composition_inputs.py](../runtime/tests/test_composition_inputs.py)，3 项）。`runtime/locks/dsh-0.2.3-alpha.2/` 已按 `@deepseek-ai/dsh@0.2.3-alpha.2`（npm dist-tag `alpha`）解析并落库，`package-lock.json` 的 SHA-256 是 `aef7b5b4ab6725496de093a6416000b6bbfdc7b7c0eb302ba2ce24510b35c821`，并用 composition 的安装参数实跑过 `npm ci --ignore-scripts --omit=optional --include=dev --install-strategy=hoisted --install-links=true`：686 个包、安装出的 `@deepseek-ai/dsh` 是 `0.2.3-alpha.2`。因此当前预检是 3 项 ok、2 项 stale、1 项 missing：
`composition.dshVersion` 与 `composition.nodeVersion` 仍是 `0.2.2-rc.1` / `24.22.1`；`pins.json` 里 OH 选中的 266 个补丁没有任何 `0.2.3-alpha.2` 的 before/after 哈希（`pinnedPatches`: 0）。prefix 自身版本与 `source-build.json` 一致，engines 为 `^24.22.3 || >=26.13.1`，其 Undici 是 `8.12.4`。

原先写死 `0.2.2-rc.1` 的三处运行时门已改成跟着组成版本走（`8143065`）：[bootstrap.mjs](../runtime/ohos/net/bootstrap.mjs) 改成精确版本对表（`0.2.3-alpha.2`+Undici `8.12.4`、`0.2.2-rc.1`+`8.11.2`，仍是精确匹配），[link-dsh.mjs](../runtime/ohos/process/link-dsh.mjs) 改为要求三个 subprocess 包与已安装 CLI 版本一致，[prepare-inputs.py](../runtime/ohos/package/prepare-inputs.py) 的 lock 目录从 `composition.dshVersion` 推导。bootstrap 这一处已实测：改动前对 alpha.2 prefix 报 `ERR_OHOS_NET_DSH_ENTRY`，改动后接受并装上 fetch；把 Undici 换成 `8.11.2` 的不匹配组合仍被拒绝。iOS 侧 Swift 的 `nodeVersion == "24.22.1"` 校验和 `prepare-engine.sh` 的 NodeMobile pin 仍要随 framework 一起改。

**pin 必须在 lock 树上算，不能在 pnpm 闭包上算。** 同一份 alpha.2 源码，`engine_source.py assess` 跑出来的结果会因 prefix 来源不同而变：对 pnpm 闭包是 `155 replays-unpinned / 110 needs-port / 1 upstream-satisfied`，对用 `runtime/locks/dsh-0.2.3-alpha.2` 做的 `npm ci` 树是 `153 / 113 / 0`。有 5 个补丁状态不同，其中 `fs-parent-kind`（已记录为 upstream-satisfied）在 npm-ci 树上其实是 `needs-port`——因为 npm 与 pnpm 解析出的传递依赖版本不同（实测 600 vs 660 个包、68 个同名不同版本）。compose 消费的是 lock 装出来的树，所以后续 pin 与退役结论都要以 lock 树为准，否则会把 pins 记到永远不出现的字节上。这条结论现在由 CI 机器产出：[run 46136764424](https://github.com/weishixiao/DSH-Ha/actions/runs/46136764424) 的 `engine-source-lock-assessment`（artifact `15259638774`）在 Linux 上按 compose 的安装参数装出 lock 树后测得 `{replays-unpinned: 153, needs-port: 113}`，与本地一致；`npm ci` 生成的 `node_modules/.bin` 链接在取摘要前被删除，因为 `tree_digest()` 拒绝任何符号链接。

**按 `series` 顺序真正应用时，alpha.2 的 OH 链在第 3 个补丁就断了。** `assess` 是逐个补丁对**原始树**判断能否重放，所以“153 条可重放”不等于“能按顺序装起来”。用 `rtbuild.py patch-dsh --record`（配合新增的 `--pins` 指向 pins 副本，不写仓库 `pins.json`）在 lock 树上实跑：前两条（`cordis-effect-dispose-completion.diff`、`cordis-effect-setup-retention.diff`）成功，第三条 `cordis-inspect-catalog-on-query.diff` 在 `node_modules/@deepseek-ai/dsh-tool-cordis/lib/types/providers.js` 上 `hunk 1 matches 0 places`——alpha.2 该文件多了 `getDshRuntimeVersion` / `InspectError` 两条 import，导致补丁首段上下文不再匹配。也就是说移植工作要从这条开始，不能靠重记哈希绕过。

逐条定位这份清单的工具是 [list-patch-drift.py](../runtime/sources/deepseek-harness/patches-alpha2/list-patch-drift.py)（测试 [test_patch_drift.py](../runtime/tests/test_patch_drift.py) 3 项）：它按 `series` 顺序在内存里累加已应用结果，对每条补丁报告“能应用”或“第几个 hunk 在哪个文件失配”，且只读、不改 prefix。对 alpha.2 lock 树的实测是 **153 条能应用 / 113 条被卡住**（与 `assess` 的分类一致，互为交叉验证），失败原因全部是 `hunk N matches 0 places`，涉及 `dsh-tool-cordis`、`dsh-plugin-manager`、`@earendil-works/pi-ai`、`dsh-host-webserver`、`dsh-client-hmr`、`dsh-fs-local`、`dsh-session-persistence-jsonl` 等包。同一份 JSON 随 `engine-source-lock-assessment` 工件上传；[run 46146533217](https://github.com/weishixiao/DSH-Ha/actions/runs/46146533217)（artifact `15263752642`）里 CI 自己也产出 `patch-drift.json`，读数是 `{applies: 153, blocked: 113}`，第一条被卡仍是 `cordis-inspect-catalog-on-query.diff`。

这两份清单现在也由 CI 产出机器证据：`engine-source.yml` 的 `workflow_dispatch` 加了 `migration_report` 开关，打开后在 Linux 构建出的 prefix 上跑两个检查器并上传 `engine-source-migration-gates`。[run 46130022266](https://github.com/weishixiao/DSH-Ha/actions/runs/46130022266)（artifact id `15257377902`）的结果与本地一致：composition `{stale: 2, missing: 2, ok: 2, info: 2}`；seam `{ok: 42, stale-anchor: 21, missing-target: 2}`，按作用域是 diagnostic 31 ok/16 stale/2 missing、attachment 3 ok/4 stale、activity 7 ok/1 stale、preload 1 ok。默认的 `main` 推送不跑这两步，所以不会把还在迁移中的缺口变成红灯。

2026-11-30 续接：前三份 alpha.2 候选基础上，新增 [plugin-manager-cancel-tree-confirmation-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/plugin-manager-cancel-tree-confirmation-alpha2.diff)。四份候选均能对 lock 树逐条唯一应用；有序链为 **158 applies / 108 blocked**，首个阻断已移到 `route-guard.diff`。第四份保留 alpha.2 新增的 `expected` 参数、透传和 unexpected-package 检查，守卫新增/删除代码与旧补丁的差异仅为该参数的兼容。实际生成的 alpha.2 模块通过 Node 语法检查及 `plugin-manager-cancel-tree.test.mjs` 的 14 项守卫测试；`test_patch_drift.py` 的 3 项测试通过。仍未登记 alpha.2 pins，默认组成版本未切换。

路由补丁已按新接口移植为 [route-guard-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/route-guard-alpha2.diff)：HTTP/upgrade 复用上游 `authorize`，保留 cancellation、Peer 和 waterfall；named routes 默认要求认证、显式 deny 仍 deny，`/connect` 与 `/oauth/callback` 沿用上游策略；未命名 fallback 保持原策略。`dshGoRouteRejection` 保留作 bridge 的 patched 检测标记，但不再调用已移除的 `connection.requestRejection(req)`。真实 alpha.2 WebServer + 合成 admission provider 的 7 项 HTTP/upgrade 回归通过，模块语法检查通过，输入 prefix 字节未变；检查器 [validate-route-guard.py](../runtime/sources/deepseek-harness/patches-alpha2/validate-route-guard.py) 已接入 `migration_report` 的 lock 树 CI。五份候选独立应用均通过，有序扫描为 **159 applies / 107 blocked**，首阻断前移到 `client-hmr-closed-response.diff`。该 HMR 补丁的旧 SSE `connect(res)` 已被上游 Remote async stream 替换，需要先核实取消/订阅清理语义，不能凭缺失旧锚点就声明迁移完成。

另修复一个实际特化回归：共享网络 bootstrap 在 `8143065` 改为版本对表后，iOS `DIAGNOSTIC_EDITS` 仍寻找旧的完整版本文案，实际输入触发 `ValueError: iOS diagnostic differs from composed input: runtime/ohos/net/bootstrap.mjs`。现按当前固定文案做精确替换，DSH/Undici 版本对表和错误码保持原样。新增真实源文件回归测试先红后绿，并接入 iOS compile；该测试加 seam/patch-drift 测试共 8 项通过。这仅证明该锚点修复，完整 iOS prepare/compile 结果仍以 CI 为准。

### 后续客户端移植（2026-11-30）

- [client-hmr-closed-response-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/client-hmr-closed-response-alpha2.diff) 将旧 SSE 已断开订阅保护迁移到 Remote `follow(signal)`：取消立即从 followers 集合移除，避免 generator 停在 baseline yield 后不再恢复时持续保留/接收帧。新增真实方法回归在 pristine 上 **6 pass / 1 fail**，移植后 **7 pass / 0 fail**，同时保留原 finally、close 与 Peer principal 路径。未退役/删除旧补丁。
- [client-modules-manifest-read-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/client-modules-manifest-read-alpha2.diff) 复用定位时第一次读取的 manifest，同时保留 alpha.2 的 unreadable-manifest catch。文件在两次读取间被替换的回归在 pristine 复现，移植后元数据快照与 malformed child/ancestor 两项测试通过。
- [web-composer-mobile-newline-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/web-composer-mobile-newline-alpha2.diff) 针对压缩版客户端的唯一 Enter callback 位置插入原移动换行条件，其余 bundle 字节保持原样。Acorn 解析实际 bundle 回调后执行的 7 项测试通过：移动换行、Ctrl/Meta 加速提交、桌面提交、弹层、IME/Shift 与 repeat/不可提交。pristine 移动 Enter 用例先失败。

三份候选均通过语法与有序链验证，原 prefix 未改；`validate-hmr-closed-response.py` / `validate-client-ports.py` 已接入 opt-in lock 树 CI，并输出 before/after/patch/test 摘要与回归日志。八份候选替换后的扫描为 **162 applies / 104 blocked**，首个阻断前移到 `zz-direct-runtime.diff`（`dsh-fs-local/lib/index.js` hunk2）。正式 composition/pins 仍未改变，完整链与 alpha.2 iOS runtime.zip 尚未完成。

Direct runtime 也已移植为 [zz-direct-runtime-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/zz-direct-runtime-alpha2.diff)，涉及九个模块。alpha.2 的 `FsTargetKey` 品牌构造已换为 `brandString`，PTY 加载器为 `loadNodePty`；工作目录方法文档与 sandbox-policy 根选择也发生重排。移植保持新版的 session root 优先级、无效根错误、进程取消和 owner 清理流程，只在原 typed boundary 加入 Direct 映射；未改 additional writable grants。九个实际模块语法通过，九项源方法边界测试通过（映射、无Direct对照、symlink/ancestor越界、proot-only、missing目标、cwd回退、executable与取消、policy根选择），prefix字节未变。真实PTY启动与设备验证尚未执行。`validate-direct-runtime.py` 已接入lock树CI；九份候选的有序扫描为 **163 applies / 103 blocked**，下一条为 `zzz-config-editor-path.diff`。其alpha.2 ConfigEditor使用 `parseEntryYaml` 取代旧 `yaml.load`，下轮须保留新的Context root与恢复流程并复用boot parser。

配置编辑器路径补丁已移植为 [zzz-config-editor-path-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/zzz-config-editor-path-alpha2.diff)：alpha.2 使用 `parseEntryYaml` 取代旧 `yaml.load`，候选改为 boot 的 `parsePatchList` 并导出该函数，保留新 `Context.root`、写入和回滚代码。真实 boot 与 ConfigEditor 模块能共同导入；9 项 parser 回归通过，包括中文/空格、绝对/相对/URL/包名、insert+edit identity、后续覆盖、嵌套组、literal assertion、!!js和异常输入。两个模块语法通过、prefix unchanged；检查器 `validate-config-editor-path.py` 已接入 migration_report。完整Host热重载/失败回滚未在这组测试中执行。十份候选有序扫描 **164 applies /102 blocked**，下一条 `zzz-title-cache-refresh.diff`；alpha.2 已将 listMetadata reader 所有权移到 sessionQuery，移植不可恢复旧字段或覆盖新版列表逻辑。

[zzz-title-cache-refresh-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/zzz-title-cache-refresh-alpha2.diff) 已完成四模块移植：保留 alpha.2 的 sessionQuery reader 所有权，不恢复移除的 `listMetadata` 字段，其他刷新/并发逻辑沿用已审查补丁。改造原回归的模块加载方式，让候选仅在临时目录执行、原prefix不改；原 Domain/list/JSON 回归与8组真实磁盘/stat/队列回归全部通过（外部替换、等长+恢复mtime、读后替换、异常数据、排队写/失败写/批量删除等），四模块语法通过。检查器 `validate-title-cache-refresh.py` 已接入Linux lock CI。十一份候选的扫描 **166 applies /100 blocked**，首阻断为 `zzzz-plugin-config-readability.diff` 的webserver hunk1；该补丁与新route-guard共用模块，下一步须在候选叠加状态核对新认证/Peer流程。

[zzzz-plugin-config-readability-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/zzzz-plugin-config-readability-alpha2.diff) 已移植三模块：boot只读退休bundle过滤与ConfigEditor.canWrite沿用原逻辑，webserver改在新版HTTP admission拒绝分支仅为插件配置503写JSON，保留route候选的Peer/abort和其他HTTP/upgrade路径。11项真实文件canWrite/readOnly回归与10项实际WebServer监听器回归通过（含HEAD、精确子树边界、401/503区分）；旧测试profile.overlays夹具已按alpha.2改为overlayPaths真实文件。三模块语法、独立应用和候选叠加通过，prefix unchanged；`validate-plugin-config-readability.py`已接入Linux lock CI。十二份候选有序扫描为 **167 applies /99 blocked**，首阻断为 `zzzzzz-session-deletion.diff`（JSONL persistence hunk3）。尚未核验完整Host和设备；composition/pins仍未改。

会话删除候选 [zzzzzz-session-deletion-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/zzzzzz-session-deletion-alpha2.diff) 已通过九模块语法、独立应用与有序链验证；十三份候选扫描 **171 applies /95 blocked**，首阻断 `zzzzzzz-atomic-claim-write-failure.diff`。移植保留新JSONL parentSource种子append/flush/close流程、listed identity/revision、agent lifetimeSignal；factory已不再传parentAgent，改用companion现有 `assertParent(session.header)` 检查父会话；projection guard上下文收窄以兼容前序refresh方法。8项实际源码方法回归通过。独立硬链接测试prefix已按31条前序patch应用并复制删除companion，每次写入原子replace，原prefix未改。Windows运行完整core/inbox/inherited时目录fsync报EPERM并停止，**完整持久化/租约删除尚未验证**；未放宽目录同步。`validate-session-deletion.py` 在POSIX构造隔离树运行原三套测试，Windows明确报告未运行，CI失败仍上传报告；等待Linux结果再判断完整删除兼容性。

Linux首轮删除验证 [46382420192](https://github.com/weishixiao/DSH-Ha/actions/runs/46382420192) 的接口8项、删除核心24项通过，但真实inbox超时/继承失败，报告prefix未变。原因分别是lock安装 `--omit=optional` 缺少native flock包，以及旧测试引用已改名的experimental-agent-team。验证器现仅在隔离测试prefix按同一lock的URL+SHA512提取平台native包，继承测试临时副本只换新team包名，断言不改；未伪造lease或放松fsync，等待重跑。

下一原子写补丁直接复用历史审核的 `atomic-claim-write-failure.diff`，以 [zzzzzzz-atomic-claim-write-failure-alpha2.diff](../runtime/sources/deepseek-harness/patches-alpha2/zzzzzzz-atomic-claim-write-failure-alpha2.diff) 接入系列替换；两份diff字节完全一致，lock树模块before/after SHA与原metadata完全一致。新增validator `--lock-tree` 核真实repo lock清单而非伪造source-build receipt，默认source-build分支不变；只对检出文本CRLF归一化核test/lock来源，补丁与实际模块仍精确SHA。Windows边界6/6通过，原7项为4pass/1mode差异fail/2Linux-only skip，精确匹配历史平台记录，Linux完整测试仍需CI。十四份候选扫描 **172 applies /94 blocked**，下个 `zzzzzzz-bundle-membership.diff` plugin-manager hunk1。composition与pins仍未改。

### 并行续接与删除验证闭环（2026-11-30）

工作拆为独立补丁链、fs/工作目录、iOS组成和CI核查后整合：membership保留alpha.2 readProfileState快照，原公开listBundles八项回归通过（包括2000bundle规模、JSON own属性与新错误cause）；glob候选保留上游map(detachText)并加最终省略页clone，实际glob/grep两项回归通过；input-recovery保留原agent-loop恢复，controller使用上游durable增量receipt而非恢复旧扫描，12项真实fold/facade/receipt回归通过。十七份替换扫描 **178 applies /88 blocked**，首阻断mcp-resource-lookup；仅扫描前移，整链仍未完成。

删除Linux [46400642956](https://github.com/weishixiao/DSH-Ha/actions/runs/46400642956) **success**，job141785929041；lock-assessment artifact15369474846报告prefixUnchanged=true。接口8/core24/inbox5/inherited15共 **52/52 pass、0skip**。第二次失败定位后，临时旧测试夹具按新catalog第四参数name和retired lifetime wakeDriver无副作用契约适配，仍测试其他删除输入抛错、无模型调用和无driver重启；运行时未放宽租约或fsync。

独立iOS入口 `tooling/ios/compose-alpha2.py` 接受已组成expanded payload，严格验证alpha.2/24.22.3清单、字节和身份，复用Composer/archive并在最终imports审计后原子发布。Office锚点仅对alpha.2已移除包精确处理；9项入口fixture测试、网络1项通过。真实完整mobile specializer/imports未端到端执行，部分测试mock大型seam，**没有完整alpha.2 runtime.zip**。prepare/compose新增可选--contract，默认contract/receipt原字节保持，override绑定receipt摘要并仍要求正式pins；五项contract测试、旧archive12项及迁移检查器10项通过。正式contract/pins未改。

另验收三模块 `ohos-workspace-grant-paths-alpha2.diff`：保留alpha.2 access waterfall、missing-directory factory和workspace-root/change事件，FS品牌改brandString，并缩小get上下文以兼容Direct候选。九项源码路径/取消/授权seam测试通过，原prefix未变；未宣称原生OH或设备验证。十八份候选整合后 **179 applies /87 blocked**，当前首阻断 `zzzzzzz-mcp-resource-lookup.diff`。CR+parent-kind另有30项上游满足证据，但尚未纳入正式版本化退役消费，不跳过旧补丁凑绿。

## NodeMobile 候选与剩余工作

[NodeMobile 候选来源](../runtime/sources/nodemobile-candidate/source.json) 指向完整 Node `24.22.3` Git 源码与固定 mobile recipe；20 个补丁、overlay、POSIX mode/symlink 和 Git tree 都有检查。当前审核 tree 为 `ac5acdaa0a758cd48944c49ed627c0087d29bdb8`。先前裁剪版 Node dist 输入及未归一化树证据已经废止，不作为发行依据。

[NodeMobile candidate run 46132412391](https://github.com/weishixiao/DSH-Ha/actions/runs/46132412391) **已成功**（2026-11-28，约 5 小时）。此前 46109020282 的失败不是超时：两片都编译成功后，recipe 的全局 `FRAMEWORK_TARGET_DIR` 在合成阶段被改回 `out_ios`，导致 `xcodebuild -create-xcframework` 指向不存在的路径（exit 70）；`build.py` 改为分别驱动 `arm64` / `arm64-simulator` 入口并自行合成后通过。产物 `nodemobile-candidate-framework`（artifact `15267986422`，62,889,202 字节）已下载核验：
- `NodeMobile-candidate.xcframework.tar.gz` SHA-256 `0a0660db1d5d6f0a6d9ad3f5a882282a9b8fe47b355577ba8ee650ad3ab40254`；
- 两个切片 `ios-arm64`（二进制 93,358,456 字节，sha256 `5c6b013aed824901f70647b263a2200454b7b68b157b3a05f1d6b8b1b50ab550`）与 `ios-arm64-simulator`（93,815,264 字节，sha256 `2337238d37b1896dcad09c4045c7ec429ec1815ee57732f6ad698e29a421b5a9`）；
- `include/node/node_version.h` 为 **24.22.3**，满足 alpha.2 的 `^24.22.3`；`include/node/node.h` 存在；`Node-LICENSE`/`recipe-LICENSE`/`recipe-NOTICE.md` 齐全。

2026-11-30 已再次完整下载并本地核验 artifact `15267986422`：外层 ZIP 62,889,202 字节，SHA-256 `08b4a6a2c73d3ea8f8a7f4f8b87111f2ebe4dc410d6e29673318ade39f3a8d70`；内层 tar、两片二进制摘要与上方一致，导出 `include/node/node.h`、`node_version.h=24.22.3` 及三份许可文件通过，报告 `problems=[]`。framework 自身不带 `Headers/node.h`，构建使用核验过的独立导出 include。

`prepare-engine.sh` 现在按组成 contract 选 NodeMobile，并保留 **24.22.1 / 24.22.3 两个精确 SHA 条目**；新条目正确解开 GitHub ZIP 内的 framework tar、再次校验 tar SHA、复制 notices。Swift 清单 consumer 在同一变更中保留旧版本支持，并只为 DSH `0.2.3-alpha.2` 接受新增的 Node `24.22.3`。24.22.3 的 GitHub artifact 接口需要认证，可由 CI 预先下载，或通过 `DSH_IOS_NODE_MOBILE_ARTIFACT` 传入已完整下载的 ZIP；本地供给同样强制复算固定 SHA。当前 composition 仍为旧版本，所以默认选中的仍是 24.22.1，alpha.2 的完整 iOS `runtime.zip` 尚未产出。Windows 本机未运行 Bash/Swift 编译，Bash 语法检查已接入 macOS iOS compile，完整编译以 CI 为准。
当前尚未完成：新版候选进入默认移动链、全部必要补丁的新 pins、匹配 framework 的完整 IPA 回归，以及 iOS 17.1 目标设备安装与运行验证。热更新仍是方案讨论，尚未实现或部署新版引擎热更新通道。

English: the verified unsigned IPA still uses the old mobile engine. The NodeMobile 24.22.3 framework has been downloaded and verified, and its pin plus matching Swift manifest support are present together; the default composition has not switched. Five alpha.2 patch ports and regression evidence are upgrade progress, not a deployed mobile upgrade. No target-device or hot-update completion is claimed.
