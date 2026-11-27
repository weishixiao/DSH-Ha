import Foundation
import UIKit

@MainActor
final class IOSRootTools {
  func run(_ request: IOSPhoneRequest, authorize: () async -> Bool, current: () -> Bool) async -> IOSPhoneOutcome {
    guard UIApplication.shared.applicationState == .active, UIApplication.shared.isProtectedDataAvailable,
      current(), request.expiresAt > Date().timeIntervalSince1970 * 1000 else {
      return .failure("ERR_IOS_ROOT_OWNER: 本机特权工具需要仍有效的本机会话，并在已解锁的 DSH-Ha 前台调用。")
    }
    let name = String(request.action.kind.dropFirst("root-".count))
    guard ["probe", "file_list", "file_read", "file_write", "exec"].contains(name),
      let data = request.action.params?.data(using: .utf8), data.count <= 262144,
      let args = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
      return .failure("ERR_IOS_ROOT_INPUT: Invalid typed root operation.")
    }
    guard !Task.isCancelled, current(), await authorize(), current(),
      UIApplication.shared.applicationState == .active, UIApplication.shared.isProtectedDataAvailable else {
      return .failure("ERR_IOS_ROOT_OWNER: 原工具调用已结束，没有派发。")
    }
    do {
      let value: [String: Any]
      if name == "probe" { value = await IOSRootAccess.shared.state() }
      else { value = try await IOSRootAccess.shared.perform(name, args: args, expiresAt: request.expiresAt) }
      guard current() else { return .failure("ERR_IOS_ROOT_RESULT_UNKNOWN: 原调用已结束；已派发的本机动作可能完成，请核对，不自动重放。") }
      let response = try JSONSerialization.data(withJSONObject: value, options: [.withoutEscapingSlashes, .sortedKeys])
      guard response.count <= IOSRootHelperClient.resultLimit else {
        return .failure("ERR_IOS_ROOT_RESULT: Result exceeded its bound; operation may have completed.")
      }
      return .success(String(decoding: response, as: UTF8.self))
    } catch let failure as IOSRootFailure {
      return .failure("\(failure.code): \(failure.message)")
    } catch {
      return .failure("ERR_IOS_ROOT_RESULT: Helper result could not be decoded; operation may have completed. Do not replay.")
    }
  }
}
