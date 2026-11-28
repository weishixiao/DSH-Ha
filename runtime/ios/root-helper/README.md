# DSH-Ha optional iOS root helper

This source is an optional, separately installed helper for a device whose owner already obtained root. It does not install a jailbreak or elevate the App through entitlements. The ordinary NodeMobile engine, optional Linux guest and phone tools continue without it.

The user's name `relaxin` identifies [xz1c/relaxin](https://github.com/xz1c/relaxin/blob/main/README.md); its own README advertises iOS/iPadOS 16.5.1–17.3.1 on RootHide architecture. This project has **not** verified DSH-Ha on an iOS 17.1 device or verified that helper installation, signing, sandbox socket access, `proc_pidpath`, `jbroot`, or process spawning works on that particular bootstrap. The [RootHide public header](https://github.com/xz1c/relaxin/blob/main/Vendor/Dopamine/BaseBin/_external/include/roothide.h) defines `jbroot(const char *)`; the integration resolves the already loaded symbol dynamically. A logical `/var/jb/x` maps as `jbroot("/x")`. If that symbol is absent, an existing `/var/jb` is used. A randomized RootHide path is never guessed or searched globally.

Build on macOS with the iPhoneOS SDK:

```sh
SDK=$(xcrun --sdk iphoneos --show-sdk-path)
xcrun clang -fobjc-arc -target arm64-apple-ios15.0 -isysroot "$SDK" \
  runtime/ios/root-helper/main.m -framework Foundation -o dsh-ha-root-helper
```

The packaging entry is `tooling/ios/package-root-helper.sh`. Its output is separate from the IPA: signing/trust and installing it belongs to the actual bootstrap. The launchd plist in this directory is a **template**, not an install-ready service. The root installer must replace every placeholder with verified absolute paths:

- `__DSH_HA_HELPER_PATH__`: the installed helper executable.
- `__DSH_HA_APP_BUNDLE__`: this installation's DSH-Ha App bundle. Its identifier must be `io.github.weishixiao.dshha`; its executable must be root-owned and not group/world writable. Updating or reinstalling into another container requires updating the pinned path.
- `__DSH_HA_SOCKET_PATH__`: the bootstrap-resolved `/var/jb/var/run/dshha.sock`. Create its parent under the real bootstrap root first. AF_UNIX paths have a small byte limit; an excessive resolved path returns a factual error.
- `__DSH_HA_CLIENT_SECRET_FILE__`: a root-owned regular file with mode `0600`, containing one independently generated 64-character lowercase hex key, optionally followed by a newline. Generate it on the user's device, for example with `openssl rand -hex 32` into the root-only file. Do not put that value in CI, process arguments, repository files or diagnostics.

Start the installed helper through the owner's root bootstrap/launchd service. The packaged helper is signed ad hoc with `dsh-ha-root-helper.entitlements` (`platform-application`, `com.apple.private.security.container-required` false): without them RootHide's launchd refuses to spawn the job and records exit code 78 `EX_CONFIG`, even when the same binary runs by hand. It requires real `getuid()==0 && geteuid()==0`; otherwise it exits 77. It does not call `setuid`, `su`, or install a privilege mechanism. Socket creation failures and protected filesystem failures retain POSIX error numbers. The socket is root-owned, group 501, mode `0660`. Bootstrap sandbox rules must actually allow the App to connect; the integration does not infer that entitlement changes grant access.

In DSH-Ha's **local iOS phone settings**, enter the same pairing key once and explicitly enable local privilege. The key is stored in a private `WhenUnlockedThisDeviceOnly` Keychain item, never returned by the status API. The `dsh/phone` methods are `getRootState`, `setRootEnabled({enabled})`, and `setRootPairingToken({token})`; an empty token clears pairing. `enabled` and `requestedEnabled` mean user preference. Only `available`/`elevated` and the reported helper UID/eUID represent successful root verification. No engine restart is needed for switch or pairing changes.

The existing iOS Cordis phone plugin registers `mcp__root__probe`, `file_list`, `file_read`, `file_write`, and `exec`. Calls use its existing run/session/call owner and memory-only native bridge credential. Root calls are foreground-only. Before actual dispatch, the Swift layer rechecks user preference, cancellation/deadline, Keychain pairing, and real helper identity. Already dispatched work is not rolled back by disabling the switch, cancelling a conversation, or losing the result; it is never automatically replayed.

The helper exposes no HTTP/TCP listener. It checks the AF_UNIX caller PID's resolved executable against the root-installed App path, then authenticates an HMAC-SHA256 over the exact base64 payload bytes. The payload contains protocol version, UUID, timestamp, typed operation and arguments; it expires in 60 seconds and IDs are consumed once. Thus same-UID clients and the App's unpaired Node environment do not obtain root just by opening the socket. Pairing is a privilege credential; possession and control of the already-root environment remain trusted.

File access is to actual iOS host paths, distinct from the guest Linux disk. Reads/writes only accept ordinary files, do not follow the final symlink, and have a 65536-byte content limit. Writes replace file contents and may have partly changed a file when an error occurs. `exec` accepts absolute executable/cwd plus an argument array, not a shell string. It has at most 64 arguments, 65536 total argument bytes, 30 seconds, and 65536 output bytes. It reports exit code, signal, timeout and truncation; nonzero exit is not success. Standard input is `/dev/null`; environment is fixed and contains no App credentials. Shell execution remains possible only if an explicit executable/argv deliberately selects a shell. Device output is wrapped as untrusted content.

Desktop validation covers schemas, owner/bridge behavior and error contracts. macOS compilation, signed installation, launchd behavior, RootHide remapping, real `id`/file operations, process cleanup, App upgrade path changes and non-jailbroken regressions require device validation. A green static test does not establish iOS 17.1 compatibility.
