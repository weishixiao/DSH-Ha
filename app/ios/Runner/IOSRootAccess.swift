import Foundation
import Darwin
import Security
import CryptoKit

struct IOSRootFailure: Error {
  let code: String
  let message: String
}

/// Optional RootHide symbol lookup; no entitlement or OS-version inference grants root.
enum IOSRootPaths {
  // Keep the suffix short: RootHide prefixes may approach sockaddr_un's 104 bytes.
  static let logicalSocket = "/var/jb/var/run/dshha.sock"
  // A TrollStore-signed App is a plain sandboxed App: its own data container is the
  // only place it may open, so connect() to the bootstrap root is refused with EPERM.
  // The helper binds there instead. Kept at the container root and short so that the
  // longest form ("/private/var/mobile/Containers/Data/Application/<UUID>/") stays well
  // inside sockaddr_un's 104-byte sun_path, and so no system purge rule applies.
  static var containerSocket: String { NSHomeDirectory() + "/dshha.sock" }
  static var socketCandidates: [String] {
    let mapped = resolve(logicalSocket)
    return mapped == containerSocket ? [mapped] : [mapped, containerSocket]
  }
  private typealias Remap = @convention(c) (UnsafePointer<CChar>) -> UnsafePointer<CChar>?
  static func resolve(_ path: String) -> String {
    guard path == "/var/jb" || path.hasPrefix("/var/jb/") else { return path }
    guard let handle = dlopen(nil, RTLD_NOW) else { return path }
    defer { dlclose(handle) }
    guard let address = dlsym(handle, "jbroot") else { return path }
    let remap = unsafeBitCast(address, to: Remap.self)
    let relative = path == "/var/jb" ? "/" : path.hasPrefix("/var/jb/") ? String(path.dropFirst(7)) : path
    return relative.withCString { input in
      guard let result = remap(input), result.pointee == 47 else { return path }
      return String(cString: result)
    }
  }
  static func jailbreakRoot() -> String? {
    let mapped = resolve("/var/jb")
    guard let path = realpath(mapped, nil) else { return nil }
    defer { free(path) }
    let result = String(cString: path)
    var value = stat()
    guard result != "/", stat(result, &value) == 0, (value.st_mode & S_IFMT) == S_IFDIR else { return nil }
    return result
  }
}

/// AF_UNIX only. The daemon pins the installed App executable; the App also checks
/// the server UID. Nothing here opens a network listener, invokes su, or changes UID.
enum IOSRootPairing {
  private static let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
    kSecAttrService as String: "io.github.weishixiao.dshha.root-helper", kSecAttrAccount as String: "pairing"]
  static func read() throws -> Data? {
    var request = query; request[kSecReturnData as String] = true; request[kSecMatchLimit as String] = kSecMatchLimitOne
    var value: CFTypeRef?
    let status = SecItemCopyMatching(request as CFDictionary, &value)
    if status == errSecItemNotFound { return nil }
    guard status == errSecSuccess, let data = value as? Data, data.count == 32 else {
      throw IOSRootFailure(code: "ios_root_pairing_unavailable", message: "Keychain pairing data is unavailable (OSStatus=\(status)).")
    }
    return data
  }
  static func replace(_ token: String) throws {
    guard token.isEmpty || token.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil else {
      throw IOSRootFailure(code: "ERR_IOS_ROOT_INPUT", message: "Expected 64 lowercase hex pairing characters.")
    }
    if token.isEmpty {
      let status = SecItemDelete(query as CFDictionary)
      guard status == errSecSuccess || status == errSecItemNotFound else { throw IOSRootFailure(code: "ios_root_pairing_unavailable", message: "Keychain delete failed (OSStatus=\(status)).") }
      return
    }
    var bytes = Data()
    for index in stride(from: 0, to: token.count, by: 2) {
      let start = token.index(token.startIndex, offsetBy: index), end = token.index(start, offsetBy: 2)
      bytes.append(UInt8(token[start..<end], radix: 16)!)
    }
    let update: [String: Any] = [kSecValueData as String: bytes]
    var status = SecItemUpdate(query as CFDictionary, update as CFDictionary)
    if status == errSecItemNotFound {
      var insert = query; insert[kSecValueData as String] = bytes
      insert[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
      status = SecItemAdd(insert as CFDictionary, nil)
    }
    guard status == errSecSuccess else { throw IOSRootFailure(code: "ios_root_pairing_unavailable", message: "Keychain update failed (OSStatus=\(status)).") }
  }
}

struct IOSRootHelperClient {
  static let resultLimit = 128 * 1024
  func call(_ operation: String, args: [String: Any] = [:]) throws -> [String: Any] {
    let identifier = UUID().uuidString.lowercased()
    guard let secret = try IOSRootPairing.read() else { throw IOSRootFailure(code: "ios_root_pairing_required", message: "请先配置 root helper 安装步骤生成的本机配对密钥。") }
    let payload = try JSONSerialization.data(withJSONObject: ["v": 1, "id": identifier, "op": operation, "args": args,
      "timestamp": Date().timeIntervalSince1970])
    let mac = HMAC<SHA256>.authenticationCode(for: payload, using: SymmetricKey(data: secret)).map { String(format: "%02x", $0) }.joined()
    var request = try JSONSerialization.data(withJSONObject: ["payload": payload.base64EncodedString(), "mac": mac])
    guard request.count <= 262144 else { throw IOSRootFailure(code: "ERR_IOS_ROOT_INPUT", message: "Root request exceeds 262144 bytes.") }
    request.append(10)
    let fd = try connectHelper()
    defer { close(fd) }
    try request.withUnsafeBytes { bytes in
      var offset = 0
      while offset < bytes.count {
        let count = Darwin.write(fd, bytes.baseAddress!.advanced(by: offset), bytes.count - offset)
        if count < 0, errno == EINTR { continue }
        guard count > 0 else { throw failure("ios_root_ipc_denied", "write helper request (result unknown)") }
        offset += count
      }
    }
    var response = Data(), chunk = [UInt8](repeating: 0, count: 4096)
    while true {
      let count = Darwin.read(fd, &chunk, chunk.count)
      if count < 0, errno == EINTR { continue }
      guard count > 0 else { throw failure("ios_root_ipc_denied", "read helper response (result unknown)") }
      response.append(contentsOf: chunk.prefix(count))
      guard response.count <= Self.resultLimit else { throw IOSRootFailure(code: "ERR_IOS_ROOT_RESULT", message: "Root response exceeded its bound; operation may have completed.") }
      if response.contains(10) { break }
    }
    guard response.last == 10, response.dropLast().contains(10) == false,
      let value = try JSONSerialization.jsonObject(with: response) as? [String: Any] else {
      throw IOSRootFailure(code: "ERR_IOS_ROOT_RESULT", message: "Invalid helper JSON response; operation may have completed.")
    }
    return try Self.validate(value, identifier: identifier)
  }
  static func validate(_ value: [String: Any], identifier: String) throws -> [String: Any] {
    // A peer rejection intentionally has no request id because the body was never read.
    if value["v"] as? Int == 1, value["ok"] as? Bool == false,
      let error = value["error"] as? [String: Any], let code = error["code"] as? String, let message = error["message"] as? String {
      throw IOSRootFailure(code: code, message: message)
    }
    guard value["v"] as? Int == 1, value["id"] as? String == identifier, value["ok"] as? Bool == true else {
      throw IOSRootFailure(code: "ERR_IOS_ROOT_RESULT", message: "Helper response does not match this request; do not replay.")
    }
    return value
  }
  /// Tries each candidate endpoint in order; the first that answers returns a connected fd.
  /// The helper socket may live in the bootstrap root (only reachable when the App's
  /// sandbox allows it) or in the App's own data container (always reachable).
  private func connectHelper() throws -> Int32 {
    var firstFailure: IOSRootFailure?
    var firstProceduralFailure: IOSRootFailure?
    func remember(_ failure: IOSRootFailure, procedural: Bool) {
      if firstFailure == nil { firstFailure = failure }
      if procedural, firstProceduralFailure == nil { firstProceduralFailure = failure }
    }
    for path in IOSRootPaths.socketCandidates {
      var info = stat()
      guard lstat(path, &info) == 0 else { remember(failure("ios_root_helper_missing", "lstat \(path)"), procedural: false); continue }
      guard (info.st_mode & S_IFMT) == S_IFSOCK, info.st_uid == 0 else {
        remember(IOSRootFailure(code: "ios_root_ipc_denied", message: "Helper endpoint is not a root-owned Unix socket: \(path)"), procedural: true)
        continue
      }
      var address = sockaddr_un()
      address.sun_family = sa_family_t(AF_UNIX)
      let encoded = Array(path.utf8) + [0]
      guard encoded.count <= MemoryLayout.size(ofValue: address.sun_path) else {
        remember(IOSRootFailure(code: "ios_root_ipc_denied", message: "Helper socket path exceeds sockaddr_un capacity: \(path)"), procedural: true)
        continue
      }
      withUnsafeMutableBytes(of: &address.sun_path) { bytes in encoded.withUnsafeBytes { source in
        bytes.baseAddress!.copyMemory(from: source.baseAddress!, byteCount: source.count)
      } }
      let fd = socket(AF_UNIX, SOCK_STREAM, 0)
      guard fd >= 0 else { throw failure("ios_root_ipc_denied", "socket") }
      var noSigpipe: Int32 = 1
      setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &noSigpipe, socklen_t(MemoryLayout.size(ofValue: noSigpipe)))
      var timeout = timeval(tv_sec: 40, tv_usec: 0)
      setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, socklen_t(MemoryLayout.size(ofValue: timeout)))
      setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, socklen_t(MemoryLayout.size(ofValue: timeout)))
      let connected = withUnsafePointer(to: &address) { pointer in
        pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size)) }
      }
      if connected != 0 {
        remember(failure("ios_root_ipc_denied", "connect helper socket \(path)"), procedural: true)
        close(fd)
        continue
      }
      var uid: uid_t = 0, gid: gid_t = 0
      guard getpeereid(fd, &uid, &gid) == 0, uid == 0 else {
        close(fd)
        throw IOSRootFailure(code: "ios_root_ipc_denied", message: "Connected helper peer is not root: \(path)")
      }
      return fd
    }
    throw firstProceduralFailure ?? firstFailure ?? IOSRootFailure(code: "ios_root_helper_missing", message: "未找到 root helper socket。")
  }
  private func failure(_ code: String, _ operation: String) -> IOSRootFailure {
    let number = errno
    return IOSRootFailure(code: code, message: "\(operation): errno=\(number) (\(String(cString: strerror(number))))")
  }
}

/// The user controls this switch from the local Flutter channel. Requests remain
/// bound to the existing native bridge's run/session/call and its memory-only key.
private final class IOSRootDispatchLease {
  private let lock = NSLock()
  private var cancelled = false
  func cancel() { lock.lock(); cancelled = true; lock.unlock() }
  func valid(until deadline: Double) -> Bool {
    lock.lock(); defer { lock.unlock() }
    return !cancelled && Date().timeIntervalSince1970 * 1000 < deadline
  }
}

final class IOSRootAccess {
  static let shared = IOSRootAccess()
  private let queue = DispatchQueue(label: "dsh.ios.root", qos: .userInitiated)
  private let key = "dsh.ios.root.enabled"
  var requestedEnabled: Bool { UserDefaults.standard.bool(forKey: key) }
  func setEnabled(_ enabled: Bool) { UserDefaults.standard.set(enabled, forKey: key) }
  func state() async -> [String: Any] {
    await withCheckedContinuation { continuation in
      queue.async { continuation.resume(returning: self.snapshot()) }
    }
  }
  private func snapshot() -> [String: Any] {
    let enabled = requestedEnabled
    var state: [String: Any] = ["schema": 1, "requestedEnabled": enabled, "enabled": enabled,
      "appUid": Int(getuid()), "appEuid": Int(geteuid()), "helperAvailable": false,
      "available": false, "elevated": false, "reasonCode": enabled ? "ios_root_helper_missing" : "disabled",
      "reason": enabled ? "Root helper has not been verified." : "本机特权未启用。"]
    if let root = IOSRootPaths.jailbreakRoot() { state["jailbreakRoot"] = root }
    state["paired"] = ((try? IOSRootPairing.read()) ?? nil) != nil
    do {
      let identity = try IOSRootHelperClient().call("identity")
      let uid = identity["uid"] as? Int, euid = identity["euid"] as? Int
      let elevated = uid == 0 && euid == 0
      state["helperAvailable"] = true; state["helperUid"] = uid; state["helperEuid"] = euid
      state["elevated"] = elevated; state["available"] = elevated
      if let root = identity["jailbreakRoot"] as? String, !root.isEmpty { state["jailbreakRoot"] = root }
      state["reasonCode"] = enabled ? (elevated ? "available" : "ios_root_helper_not_root") : "disabled"
      state["reason"] = enabled ? (elevated ? "已连接实际 uid/euid 0 的本机 helper。" : "Helper 的实际 UID/eUID 不是 0。") : "本机特权未启用。"
    } catch let error as IOSRootFailure {
      if enabled { state["reasonCode"] = error.code; state["reason"] = error.message }
    } catch {
      if enabled { state["reasonCode"] = "ERR_IOS_ROOT_RESULT"; state["reason"] = "Helper response could not be decoded." }
    }
    return state
  }
  func perform(_ operation: String, args: [String: Any], expiresAt: Double) async throws -> [String: Any] {
    let lease = IOSRootDispatchLease()
    return try await withTaskCancellationHandler(operation: {
      try Task.checkCancellation()
      return try await withCheckedThrowingContinuation { continuation in
      queue.async {
        do {
          guard self.requestedEnabled else { throw IOSRootFailure(code: "disabled", message: "用户尚未在 DSH-Ha 开启本机特权。") }
          let client = IOSRootHelperClient()
          let identity = try client.call("identity")
          guard identity["uid"] as? Int == 0, identity["euid"] as? Int == 0 else {
            throw IOSRootFailure(code: "ios_root_helper_not_root", message: "Helper does not have actual uid/euid 0.")
          }
          guard self.requestedEnabled else { throw IOSRootFailure(code: "disabled", message: "本机特权已关闭。") }
          guard lease.valid(until: expiresAt) else { throw IOSRootFailure(code: "ERR_IOS_ROOT_OWNER", message: "原调用已取消或过期，没有派发本机动作。") }
          continuation.resume(returning: try client.call(operation, args: args))
        } catch { continuation.resume(throwing: error) }
      }
      }
    }, onCancel: { lease.cancel() })
  }
}
