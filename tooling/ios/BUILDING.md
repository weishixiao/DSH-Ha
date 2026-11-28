# DSH-Ha iOS 构建与未签名产物

`weishixiao/DSH-Ha` 的每次 `main` push 执行 `.github/workflows/ios-compile.yml`。原有 `feat/ios-**`、`ios/**` 分支与 `workflow_dispatch` / `workflow_call` 入口保留，模拟器、设备编译、引擎回归、iSH guest、Swift 合同与 archive 检查仍运行。

## 产物与工具链

- `ios-unsigned-ipa` artifact 内含 `DSH-Ha-unsigned.ipa`，是带 `Payload/Runner.app` 的未签名 archive。CI 不导入 Apple 证书/profile，不运行发布或真机安装。
- `ios-rootless-helper-deb` artifact 内含 `dsh-ha-root-helper_<version>_iphoneos-arm64.deb`。这是独立 helper 的未签名 rootless 文件布局，不内嵌进 IPA。
- macOS runner 使用 Xcode 26.6、Flutter 3.47.7（下载 SHA-256 校验）、NodeMobile 24.22.1 与已锁定 Rust 工具链。`prepare-engine.sh` 从锁定 npm 输入重建引擎；不从原维护者 Actions 下载预编译产物。缓存未命中会重新构建。
- 项目当前 Xcode 主应用/扩展 deployment target 为 iOS 15.0，PhoneRunner 为 iOS 16.0；特定 CoreDevice typecheck 使用 iOS 17 simulator target。helper 编译目标为 `arm64-apple-ios15.0`。这些是编译下限，不能据此推断 iOS 17.1、特定设备或 jailbreak 的实际可用性。

本地 Mac 上的基本入口：

```bash
bash tooling/ios/prepare-engine.sh
(cd app && flutter pub get --enforce-lockfile && bash ../tooling/ios/build.sh --release --no-codesign)
RUNNER_TEMP=/absolute/output bash tooling/ios/check-archive.sh
bash tooling/ios/package-root-helper.sh /absolute/output/helper
python3 tooling/ios/test-package-root-helper.py -v
```

## NodeMobile 候选构建

`.github/workflows/nodemobile-candidate.yml` 仅手动运行，`fullbuild` 默认 false。首次先在 Ubuntu 真实保留 POSIX modes/symlinks，执行 20 个补丁重放并核对完整 Git tree；上传 `prepared.json` 和固定来源清单。`expectedTree` 为空或不匹配时停止。

手动设 `fullbuild=true` 后，只有 Ubuntu 验证成功且输出非空 reviewed tree 才进入 macOS 26 arm64/Xcode full-flavor 编译，并再次 prepare/核树。作业预算 180 分钟是硬超时，尚未实测完整编译耗时，不承诺该预算内成功。候选 framework（含其原有 headers）与 source receipt 独立上传，不修改默认 NodeMobile pin，也不代表 iOS 17.1 或真机兼容性成立。

## helper 安装输入

DEB 中包含逻辑 rootless 路径 `var/jb/usr/libexec/dsh-ha-root-helper` 和 LaunchDaemon plist。模板保留 `__DSH_HA_HELPER_PATH__`、`__DSH_HA_APP_BUNDLE__`、`__DSH_HA_SOCKET_PATH__`、`__DSH_HA_CLIENT_SECRET_FILE__`，安装者应按目标 bootstrap/RootHide 的实际 remap 后路径替换，不能原封不动启动。App 路径还必须满足 helper 的 root-owned executable 和 bundle identifier 检查；当前产品 ID 为 `io.github.weishixiao.dshha`。

socket 的逻辑路径为 `/var/jb/var/run/dshha.sock`；RootHide 使用实际 `jbroot()` 映射后的绝对路径，短文件名用于避免超出 Unix socket 路径长度。模板使用 `--allow-app`、`--socket` 和 `--client-secret-file`，没有自动安装或加载脚本。

**socket 位置与 App 沙盒（真机结论）**：App 经 TrollStore 安装后是标准沙盒 App，`Runner.entitlements` 里的 `application-groups` 会被整体丢弃，实际只能访问自己的 data 容器。因此 helper 若把 socket 绑在 bootstrap/root 侧（如 `/private/var/run/dshha.sock`），App `connect()` 必被沙盒拒绝并返回 `EPERM`（`ios_root_ipc_denied`，`errno=1`）。正确做法是让 `--socket` 指向 App data 容器内的路径，例如 `<data 容器>/dshha.sock`（App 侧即 `NSHomeDirectory() + "/dshha.sock"`）；App 侧按候选顺序尝试逻辑路径与容器路径，命中即用。

放在容器根目录而不是 `tmp/`：`tmp` 有被系统清理的规则，而容器根目录不会。`sun_path` 只有 104 字节，容器绝对路径最长形如 `/private/var/mobile/Containers/Data/Application/<36 字符 UUID>/dshha.sock`（95 字节），仍留有余量。

data 容器 UUID 随 App 重装变化，`--socket` 必须在每次重装后重新生成（helper 若能从 `--allow-app` 的 bundle id 反查容器目录会更省事，见 helper README）。容器内 socket 在 iOS 17.1 真机上是否真的可 `connect()` 仍待验证。

在目标设备的可信 root shell 上生成仅设备本地使用的配对秘密，例如：

```bash
umask 077
openssl rand -hex 32 > /RESOLVED/ROOT_ONLY/client-secret
chmod 0600 /RESOLVED/ROOT_ONLY/client-secret
chown 0:0 /RESOLVED/ROOT_ONLY/client-secret
```

秘密文件须是 root-owned regular file、权限 0600、内容 64 位小写十六进制（可带行尾换行）。将其路径写入 `__DSH_HA_CLIENT_SECRET_FILE__`，并通过本机 App 的配对入口输入同一秘密；不要记录到日志、issue 或 CI。CI 只编译和打包模板，不生成或打包真实配对秘密。协议使用 HMAC-SHA256、请求时间戳与 nonce；这些机制及 peer executable 检查仍须在目标 bootstrap/设备联调。

helper 须由已有特权的 bootstrap 作为 root 启动，自行创建 Unix socket；包不提供提权、签名、trust-cache 或 jailbreak 安装步骤。实际 bootstrap 对 Mach-O 签名、LaunchDaemon 注册、RootHide 重定位和 socket 可达性的要求仍须在目标设备验证。包内的 `Architecture: iphoneos-arm64` 表示传统 rootless 布局；RootHide 的具体 package 架构/转换要求须由实际 bootstrap 确认。`relaxin` 名称不构成支持声明。

## 产品归属与第三方来源

产品仓库、发布资产和 helper package maintainer 归属为 `weishixiao/DSH-Ha`。以下构建来源保留原作者与许可证，不作为产品仓库 identity 替换：

- NodeMobile：`fogtape/nodejs-mobile` 固定 release 与 SHA-256，见 `prepare-engine.sh`。
- require-builtin addon：`deepseek-ai/dsh-node-addon-require-builtin` 固定 commit 与 SHA-256；DSH/npm 输入见 `runtime/locks` 与 composition pins。
- CoreDevice 原生库：`jkcoxson/idevice` 固定 commit，源码、补丁和 MIT/依赖 notices 由 `phone-self-runner/source-pins.json` 与 license inventory 管理。
- iSH：`ish/source.lock.json`、`SOURCE.txt`、`LICENSE.txt` 和本地补丁；archive 检查继续要求 framework 中携带 source/license 文本。

HarmonyOS AOT/release 链保留，但公共仓需设置 Actions variable `OHOS_BUILD_REPOSITORY=owner/private-build-repo` 才派单；未设置时跳过，避免依赖原维护者私有仓。Android release tooling 使用 `GITHUB_REPOSITORY`，本地默认 `weishixiao/DSH-Ha`；既有 APK/delta 文件命名格式保持兼容。
