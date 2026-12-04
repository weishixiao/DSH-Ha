# iOS special-trust TIPA / 特殊信任安装包

## 中文

`iOS compile` 保留 `ios-unsigned-ipa`，并从同一个已验证 runtime 的 archive 生成独立的 `ios-trollstore-tipa` 工件。

`Verify iOS TIPA signing` 可手动复用固定 run `47263990697` 的成功 Archive；先验证来源提交、Archive 与 runtime 校验步骤成功，并确认 App／runtime 源码除 entitlement 外没有变化。报告分别标记二进制来源和当前权限策略提交，明确保留来源 run 的 smoke 失败状态。此流程仅证明重签成品，不替代全量构建门禁。

- 普通 Runner 和 PhoneRunner 的 entitlement 文件不包含私有平台权限。
- `sign-tipa.py` 复制 archive；先为嵌套代码签名，再为主 App 合并 `trollstore.entitlements`，执行 ad-hoc 签名并生成 DER entitlements。
- `platform-application` 是实际权限键。`com.apple.developer.platform-application` 是此前误用的键。
- 对最终 TIPA 内的主可执行文件读回 entitlements 并逐项比对，验证归档 CRC、代码签名及 runtime SHA-256 保持一致。
- 产物含 `DSH-Ha.tipa`、`DSH-Ha.entitlements.plist` 和 `DSH-Ha.report.json`。报告分别记录签名校验结果和未验证的设备权限效果。
- 这不是 App Store/TestFlight 签名，也不是普通 Apple ID 侧载包。需要兼容的 TrollStore／越狱信任环境接受这些权限；普通重签可能删除权限。
- 权限写入不等于主进程 UID 0。现有 root helper 的安装、配对、实际 uid/euid 和 Unix socket 连通性仍须在设备上验证。旧版已安装 App 不会因源码更新而自动获得权限。

## English

`iOS compile` preserves `ios-unsigned-ipa` and builds a separate `ios-trollstore-tipa` artifact from the archive containing the same verified runtime.

`Verify iOS TIPA signing` can manually reuse the successful archive from fixed run `47263990697`. It checks source identity, successful archive/runtime verification steps, and that application/runtime sources have not changed except for entitlement inputs. The receipt distinguishes the binary source from the current signing-policy commit and preserves the source run's failed smoke checks. This proves the repackaged signature, not a successful full build.

- Normal Runner and PhoneRunner entitlement files do not request private platform permissions.
- `sign-tipa.py` copies the archive, signs nested code first, merges `trollstore.entitlements` into the main App, and creates an ad-hoc signature with DER entitlements.
- The actual key is `platform-application`, not the previously mistaken `com.apple.developer.platform-application`.
- It reads the packaged executable's entitlements back and compares every requested value, checks ZIP CRC and code signatures, and verifies that runtime SHA-256 is unchanged.
- Outputs are `DSH-Ha.tipa`, `DSH-Ha.entitlements.plist`, and `DSH-Ha.report.json`. Device permission effects remain explicitly unverified.
- This is not an App Store/TestFlight or ordinary Apple-ID sideload signature. A compatible TrollStore/jailbreak trust environment must accept the requested permissions; ordinary re-signing may remove them.
- Declared permissions do not imply UID 0. Root helper installation, pairing, actual uid/euid, and Unix socket connectivity still require device verification. Updating source does not grant permissions to an already installed old App.
