# DSH-Ha：iOS 17.1 / Relaxin 本机特权

DSH-Ha 保留 Flutter、NodeMobile 本机引擎、可选 iSH guest、远程主机和原有手机工具。在已有越狱设备上，增加独立的本机 root helper 与 `mcp__root__*` AI 工具。产品 bundle ID 为 `io.github.weishixiao.dshha`。

Relaxin 官方仓库声明面向 RootHide 架构、iOS/iPadOS 16.5.1–17.3.1。iOS 17.1 位于该声明区间内；这不代表本项目已完成特定设备上的签名、bootstrap、IPC 或系统能力验证。参考：https://github.com/xz1c/relaxin 。

## 权限模型

- helper 是独立的 LaunchDaemon，须由设备现有 bootstrap 以实际 UID/eUID 0 启动。App entitlements、版本识别或开关本身不授予 root。
- Flutter 设置页通过本机 `dsh/phone` 通道控制开关、输入配对密钥、查看状态，不通过远程主机 RPC 配置特权。
- `requestedEnabled` / `enabled` 表示用户设置；`available`、`elevated` 和 helper 的实际 UID/eUID 表示能力事实。开启设置但 helper 尚未安装、配对或启动时，工具返回明确错误。
- Swift 把配对秘密存入本机 Keychain；Dart 状态、普通偏好、仓库、IPA 与 CI 不保存秘密。helper 从 root-owned、0600 的独立秘密文件读取同一秘密。
- IPC 只使用本机 Unix socket，校验实际 root peer、安装者指定的 App executable、HMAC-SHA256、时间戳和一次性请求 ID。
- AI 调用沿用已有本机 bridge 的 run/session/call 生命周期。原调用取消或过期后不自动重放；写操作或命令派发后发生连接中断时，应先核对设备实际结果。

## 安装和启用顺序

1. 从本仓库 Actions 下载未签名 IPA 与独立 helper DEB。构建、模板占位符、签名与 bootstrap 要求见 [iOS 构建说明](../tooling/ios/BUILDING.md)。
2. 使用设备现有安装方式安装 App，并按目标 bootstrap 的规则签名/信任 helper。helper 要校验安装 App 的实际 bundle ID 和 executable 路径。
3. 在目标 bootstrap 中解析实际 RootHide jailbreak root，将 LaunchDaemon 模板中的 helper、App、socket 和秘密文件四个占位符替换为实际路径。传统 `/var/jb` 文件布局与 RootHide 动态前缀应分别处理。
4. 在设备的可信 root 环境生成配对秘密，限制秘密文件为 root-owned 0600。按 bootstrap 的既有方式注册、启动 LaunchDaemon。
5. 打开 DSH-Ha 手机操控页，在本机特权区域输入同一配对秘密，开启本机特权并刷新状态。只有 helper UID/eUID 均为 0 且连接和配对通过时，才显示可用的 elevated 状态。
6. 在本机引擎对话中先调用 `mcp__root__probe`，核对实际能力，再使用文件或设备命令工具。

## AI 工具

| 工具 | 用途 | 单次限制 |
| --- | --- | --- |
| `mcp__root__probe` | 用户设置、helper 实际权限与 jailbreak 路径探测 | 状态基于本机实际回答 |
| `mcp__root__file_list` | 列举绝对目录中的文件和类型 | 最多 200 项 |
| `mcp__root__file_read` | 读取普通文件，返回 Base64 内容 | 最多 65,536 字节，报告截断 |
| `mcp__root__file_write` | 写入 UTF-8 普通文件 | 最多 65,536 字节；错误可能发生在部分写入后 |
| `mcp__root__exec` | 执行绝对路径程序，分别传 argv 和 cwd | 最多 64 参数、30 秒；合并输出有上限 |

以上针对 iOS 宿主，不是 iSH 内部 Linux root。原有 guest 的系统盘授权和目录映射保持独立。系统路径能否访问、某设备能力能否调用，仍受当前 bootstrap、文件保护、签名与内核权限实际状态影响，工具返回实际错误码。

## 验证记录的含义

Windows 上的 Dart/Node/静态契约检查不替代 Apple 平台编译或越狱真机验证。macOS CI 负责模拟器、设备未签名编译和 helper 编译；目标 iOS 17.1 / Relaxin 真机上的安装、Keychain、RootHide 映射、socket 访问及文件读写须单独核验。
