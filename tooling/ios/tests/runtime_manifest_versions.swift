import Foundation

// Compile with the actual EngineRuntime.swift consumer on macOS.
let entries = [
  "node_modules/@deepseek-ai/dsh/lib/bin.js", "runtime/ohos/preload.mjs",
  "runtime/ohos/process/index.mjs", "runtime/ohos/process/sandbox.mjs",
  "runtime/ohos/lifecycle/index.mjs", "runtime/ohos/capabilities/index.mjs",
  "runtime/bridge/dsh-go-bridge/lib/index.js", "runtime/ohos/process/child-process.mjs",
]
let files = entries.map { RuntimeFile(path: $0, size: 0, sha256: String(repeating: "0", count: 64)) }
let cases: [(String, String, Bool)] = [
  ("0.2.2-rc.1", "24.22.1", true),
  ("0.2.3-alpha.2", "24.22.3", true),
  ("0.2.2-rc.1", "24.22.3", false),
  ("0.2.3-alpha.2", "26.13.1", false),
  ("0.2.3-alpha.2", "24.22.2", false),
]
for (dsh, node, accepted) in cases {
  let manifest = RuntimeManifest(schema: 1, runtimeVersion: "manifest-fixture", dshVersion: dsh,
                                 nodeVersion: node, files: files)
  do {
    _ = try manifest.validated()
    precondition(accepted, "Unexpectedly accepted DSH \(dsh) / Node \(node)")
  } catch let failure as EngineFailure {
    precondition(!accepted && failure.code == "ios_manifest_invalid",
                 "Unexpected validation result for DSH \(dsh) / Node \(node)")
  } catch {
    fatalError("Unexpected manifest error: \(error)")
  }
  print("PASS DSH \(dsh) / Node \(node): accepted=\(accepted)")
}
