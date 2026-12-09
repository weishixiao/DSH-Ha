# iOS special-trust TIPA / 特殊信任安装包

## 中文

`iOS compile` 保留 `ios-unsigned-ipa`，并从同一个已验证 runtime 的 archive 生成独立的 `ios-trollstore-tipa` 工件。

`Verify iOS TIPA signing` 可手动复用固定 run `47263990697` 的成功 Archive；先验证来源提交、Archive 与 runtime 校验步骤成功，并确认 App／runtime 源码除 entitlement 外没有变化。报告分别标记二进制来源和当前权限策略提交，明确保留来源 run 的 smoke 失败状态。此流程仅证明重签成品，不替代全量构建门禁。

- Runner 的基础 entitlement 已含 `platform-application`，供现有设备端 root helper socket 连接使用；PhoneRunner 基础文件未声明该项。TIPA 专用文件另为主 App 声明 `no-sandbox`、`container-required=false` 等现有权限，嵌套应用不继承这份主 App 策略。
- `sign-tipa.py` 复制 archive；先为嵌套代码签名，再为主 App 合并 `trollstore.entitlements`，执行 ad-hoc 签名并生成 DER entitlements。每个 app／appex 使用自身 bundle identifier，显式签入 `application-identifier=TROLLTROLL.<bundle-id>` 和 `com.apple.developer.team-identifier=TROLLTROLL`；keychain 与 Team/App 前缀占位符使用同一身份解析，残留占位符会中止打包。
- `platform-application` 是实际权限键。`com.apple.developer.platform-application` 是此前误用的键。
- 对最终 TIPA 内的主 App、ShareExtension、CompanionWidget 以及实际嵌入的 PhoneRunner 可执行文件逐个读回 entitlements，比对各自完整请求策略与 bundle 身份，验证归档 CRC、代码签名及 runtime SHA-256 保持一致；主 App 与 widget 的运行时共享 keychain group 也须与签名一致。
- 产物含 `DSH-Ha.tipa`、`DSH-Ha.entitlements.plist` 和 `DSH-Ha.report.json`。报告的 `packagedProcesses` 记录各进程成品身份和权限，设备权限效果单独标为未验证。安装 TrollStore 版本应选 `.tipa`，`ios-unsigned-ipa` 仍是独立的未签名构建产物。
- 这不是 App Store/TestFlight 签名，也不是普通 Apple ID 侧载包。需要兼容的 TrollStore／越狱信任环境接受这些权限；普通重签可能删除权限。
- 权限写入不等于主进程 UID 0。现有 root helper 的安装、配对、实际 uid/euid 和 Unix socket 连通性仍须在设备上验证。旧版已安装 App 不会因源码更新而自动获得权限。

## English

`iOS compile` preserves `ios-unsigned-ipa` and builds a separate `ios-trollstore-tipa` artifact from the archive containing the same verified runtime.

`Verify iOS TIPA signing` can manually reuse the successful archive from fixed run `47263990697`. It checks source identity, successful archive/runtime verification steps, and that application/runtime sources have not changed except for entitlement inputs. The receipt distinguishes the binary source from the current signing-policy commit and preserves the source run's failed smoke checks. This proves the repackaged signature, not a successful full build.

- Runner's base entitlements already include `platform-application` for the existing on-device root helper socket connection; PhoneRunner's base file does not declare it. The TIPA-specific policy additionally declares the existing `no-sandbox`, `container-required=false`, and related permissions for the main app. Nested applications do not inherit that main-app policy.
- `sign-tipa.py` copies the archive, signs nested code first, merges `trollstore.entitlements` into the main app, and creates an ad-hoc signature with DER entitlements. Each app/appex uses its own bundle identifier and explicitly receives `application-identifier=TROLLTROLL.<bundle-id>` and `com.apple.developer.team-identifier=TROLLTROLL`. Keychain and Team/App prefix placeholders resolve to the same identity; remaining placeholders stop packaging.
- The actual key is `platform-application`, not the previously mistaken `com.apple.developer.platform-application`.
- It reads back the final TIPA's main app, ShareExtension, CompanionWidget, and any embedded PhoneRunner executable entitlements, comparing each process's full requested policy and bundle identity. It also checks ZIP CRC, code signatures, unchanged runtime SHA-256, and that the main app/widget runtime keychain group matches their signed permissions.
- Outputs are `DSH-Ha.tipa`, `DSH-Ha.entitlements.plist`, and `DSH-Ha.report.json`. The report's `packagedProcesses` records each process's packaged identity and permissions; device permission effects remain explicitly unverified. Choose `.tipa` for TrollStore installation; `ios-unsigned-ipa` remains a separate unsigned build artifact.
- This is not an App Store/TestFlight or ordinary Apple-ID sideload signature. A compatible TrollStore/jailbreak trust environment must accept the requested permissions; ordinary re-signing may remove them.
- Declared permissions do not imply UID 0. Root helper installation, pairing, actual uid/euid, and Unix socket connectivity still require device verification. Updating source does not grant permissions to an already installed old App.
