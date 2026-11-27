#!/usr/bin/env bash
# Build and package the optional RootHide rootless helper. No signing is done.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
SOURCE="$ROOT/runtime/ios/root-helper/main.m"
PLIST="$ROOT/runtime/ios/root-helper/com.weishixiao.dsh-ha.root-helper.plist"
OUT="${1:-${RUNNER_TEMP:-$ROOT/dist}/ios-root-helper}"
SDK="$(xcrun --sdk iphoneos --show-sdk-path)"
CLANG="$(xcrun --sdk iphoneos --find clang)"
VERSION="${DSH_ROOT_HELPER_VERSION:-$(python3 - "$ROOT/app/pubspec.yaml" <<'PY'
import re, sys
text = open(sys.argv[1], encoding='utf-8').read()
match = re.search(r'^version:\s*([0-9]+(?:\.[0-9A-Za-z+~:-]+)*)', text, re.M)
if not match:
    raise SystemExit('version missing in app/pubspec.yaml')
print(match.group(1))
PY
)}"

[[ -s "$SOURCE" ]] || { printf 'Root helper source is missing: %s\n' "$SOURCE" >&2; exit 1; }
[[ -s "$PLIST" ]] || { printf 'LaunchDaemon template is missing: %s\n' "$PLIST" >&2; exit 1; }
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd -P)"
TEMP="$(mktemp -d "${TMPDIR:-/tmp}/dsh-ha-root-helper.XXXXXX")"
trap 'rm -rf "$TEMP"' EXIT
BINARY="$TEMP/dsh-ha-root-helper"
"$CLANG" -fobjc-arc -target arm64-apple-ios15.0 -isysroot "$SDK" \
  "$SOURCE" -framework Foundation -o "$BINARY"
file "$BINARY"
xcrun lipo "$BINARY" -verify_arch arm64
python3 -I "$ROOT/tooling/ios/package-root-helper.py" \
  --binary "$BINARY" --plist "$PLIST" --out "$OUT/dsh-ha-root-helper_${VERSION}_iphoneos-arm64.deb" \
  --version "$VERSION"
printf 'Unsigned rootless package created; configure the app-bundle placeholder and install with the target bootstrap tooling.\n'
