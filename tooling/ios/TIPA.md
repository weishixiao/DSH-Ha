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
- Runner 与 TIPA 主 App 策略均精确声明 `com.apple.security.exception.iokit-user-client-class = [AGXDeviceUserClient, IOSurfaceRootUserClient]`，不扩展其他 IOKit class。TrollStore 官方 [entitlements.plist](https://github.com/opa334/TrollStore/blob/main/TrollStore/entitlements.plist) 使用这两个 GPU 例外；其 [README](https://github.com/opa334/TrollStore/blob/main/README.md) 说明 `platform-application` 需要为访问的每个 IOKit user-client class 声明例外。已有 `platform-application`／`no-sandbox` 不代表 GPU user-client 自动可访问；platform 权限的这一副作用会影响 Metal 设备检测。嵌套进程不继承主 App 的 GPU 例外。
- 已证实的 iOS 17.1 crash：Flutter image UUID `4c4c448955553144a18127faf1593752` 与官方 dSYM 匹配，`imageOffset=551116` 符号化为 `GetRenderingAPIForProcess + 112`，对应 `rendering_api_selection.mm:54`：真机 Metal 检测返回 false 后触发 `FML_CHECK(false)`。这定位了失败路径；补齐 GPU 权限尚不证明启动崩溃已治愈。iOS 17.1 Relaxin 环境仍需重新签名安装后的真机复测，保留 Impeller 与现有 container 策略，不以关闭 Impeller 或删除 container 权限替代验证。
- 权限测试同时检查 Runner／TIPA policy 的精确 GPU 数组及成品主 App 的读回值；归档后删除整个 GPU 权限或任一 class 均须中止验证，且不生成成功报告。桌面夹具测试不证明设备接受权限或 Metal 初始化成功。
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
- Runner and the TIPA main-app policy both declare exactly `com.apple.security.exception.iokit-user-client-class = [AGXDeviceUserClient, IOSurfaceRootUserClient]`, without adding other IOKit classes. TrollStore's official [entitlements.plist](https://github.com/opa334/TrollStore/blob/main/TrollStore/entitlements.plist) contains these two GPU exceptions; its [README](https://github.com/opa334/TrollStore/blob/main/README.md) explains that `platform-application` requires an exception for each IOKit user-client class being accessed. Existing `platform-application`/`no-sandbox` entitlements do not automatically grant GPU user-client access; this platform-entitlement side effect can affect Metal device detection. Nested processes do not inherit the main app's GPU exceptions.
- Confirmed iOS 17.1 crash evidence: Flutter image UUID `4c4c448955553144a18127faf1593752` matches the official dSYM, and `imageOffset=551116` symbolizes to `GetRenderingAPIForProcess + 112`, corresponding to `rendering_api_selection.mm:54`: on a physical device, a false Metal detection result reaches `FML_CHECK(false)`. This identifies the failure path; adding GPU permissions does not yet establish that the launch crash is fixed. The iOS 17.1 Relaxin environment still needs a physical-device retest after re-signing and installation. Preserve Impeller and the existing container policy; disabling Impeller or removing container permissions is not a substitute for that verification.
- Permission tests check the exact GPU arrays in both Runner and the TIPA policy, plus the packaged main-app readback. Removing the GPU key or either class after archiving must fail verification without creating a success report. Desktop fixtures do not prove that a device accepts the permissions or initializes Metal successfully.
- Declared permissions do not imply UID 0. Root helper installation, pairing, actual uid/euid, and Unix socket connectivity still require device verification. Updating source does not grant permissions to an already installed old App.
