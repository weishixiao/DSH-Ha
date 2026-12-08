import XCTest
@testable import Runner

final class IOSRootAccessTests: XCTestCase {
  func testHelperResponseIsBoundToRequestIdentifier() throws {
    let value: [String: Any] = ["v": 1, "id": "synthetic-one", "ok": true, "uid": 0, "euid": 0]
    XCTAssertEqual(try IOSRootHelperClient.validate(value, identifier: "synthetic-one")["uid"] as? Int, 0)
    XCTAssertThrowsError(try IOSRootHelperClient.validate(value, identifier: "synthetic-other"))
    XCTAssertThrowsError(try IOSRootHelperClient.validate(["v": 2, "id": "synthetic-one", "ok": true], identifier: "synthetic-one"))
  }
  func testHelperFactsDoNotInferUidOrConvertFailureToSuccess() throws {
    let value: [String: Any] = ["v": 1, "id": "test", "ok": true, "uid": 501, "euid": 501]
    XCTAssertEqual(try IOSRootHelperClient.validate(value, identifier: "test")["euid"] as? Int, 501)
    XCTAssertThrowsError(try IOSRootHelperClient.validate(["v": 1, "ok": false,
      "error": ["code": "ERR_IOS_ROOT_PEER", "message": "Synthetic peer mismatch"]], identifier: "test")) { error in
      XCTAssertEqual((error as? IOSRootFailure)?.code, "ERR_IOS_ROOT_PEER")
    }
  }
  func testNoJailbreakSymbolLeavesLogicalPathUnchanged() {
    // On an ordinary simulator no RootHide library is injected. Device results may differ.
    #if targetEnvironment(simulator)
    XCTAssertEqual(IOSRootPaths.resolve("/var/jb/var/run/dshha.sock"), "/var/jb/var/run/dshha.sock")
    #endif
    XCTAssertEqual(IOSRootPaths.resolve("/a/synthetic/non-bootstrap-path"), "/a/synthetic/non-bootstrap-path")
  }
  func testLogicalSocketFitsInsideSockaddrUnPath() {
    // RootHide remaps the prefix; the suffix is kept short so sun_path's 103 characters hold it.
    XCTAssertEqual(IOSRootPaths.logicalSocket, "/var/jb/var/run/dshha.sock")
    XCTAssertLessThan(IOSRootPaths.logicalSocket.utf8.count, 104)
    XCTAssertLessThan(IOSRootPaths.resolve(IOSRootPaths.logicalSocket).utf8.count, 104)
  }
  func testPairingValidationRejectsInvalidSecretBeforeKeychainWrite() {
    for token in ["abc", String(repeating: "G", count: 64), String(repeating: "a", count: 63), String(repeating: "b", count: 65)] {
      XCTAssertThrowsError(try IOSRootPairing.replace(token)) { error in
        XCTAssertEqual((error as? IOSRootFailure)?.code, "ERR_IOS_ROOT_INPUT")
      }
    }
  }
}
