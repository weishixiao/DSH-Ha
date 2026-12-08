#!/usr/bin/env bash
# Prepares what the app needs to run the engine on the phone, in app/ios/Engine/
# (not in git): the pinned NodeMobile, the runtime archive composed by runtime/ohos,
# and the sources of the two native addons. Then the Xcode build (or
# tooling/ios/build-engine-native.sh) can compile the rest.
#
#   tooling/ios/prepare-engine.sh            # needs python3 >= 3.11, curl, and network
#
# Without this the app still builds and only connects to remote hosts.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT="$ROOT/app/ios/Engine"
WORK="${DSH_IOS_ENGINE_WORK:-$HOME/Library/Caches/dsh-ios-engine}"

PYTHON="${PYTHON:-python3}"
RUNTIME_ZIP=""; RUNTIME_SHA=""; VERIFY_ONLY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --runtime-zip) RUNTIME_ZIP="${2:?runtime ZIP path}"; shift 2 ;;
    --runtime-sha256) RUNTIME_SHA="${2:?runtime ZIP SHA256}"; shift 2 ;;
    --verify-runtime-only) VERIFY_ONLY=1; shift ;;
    *) printf 'Unknown prepare-engine argument: %s\n' "$1" >&2; exit 1 ;;
  esac
done
EXPLICIT=0
if [[ -n "$RUNTIME_ZIP$RUNTIME_SHA" ]]; then
  [[ -n "$RUNTIME_ZIP" && -n "$RUNTIME_SHA" ]] || {
    printf 'Provide runtime ZIP and SHA256 together\n' >&2; exit 1;
  }
  EXPLICIT=1
  # Fixed reviewed artifact identity; no relabel, recompose or writes before verification.
  "$PYTHON" - "$RUNTIME_ZIP" "$RUNTIME_SHA" <<'PY_RUNTIME_INPUT'
import hashlib, json, re, stat, sys, zipfile
from pathlib import Path

def verify_runtime(path, expected):
    if expected != 'ba216af7f44ec3ba3f8415ed298e8262cafdc939cbacbfa7f439c4338e963349':
        raise ValueError('runtime SHA is not the reviewed artifact')
    path = Path(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError('runtime ZIP checksum mismatch')
    with zipfile.ZipFile(path) as archive:
        validate_members(archive)

def validate_members(archive):
    entries = archive.infolist()
    names = [entry.filename for entry in entries]
    if len(set(names)) != len(names) or not names or names[0] != 'manifest.json':
        raise ValueError('duplicate members or missing first manifest')
    manifest_bytes = archive.read('manifest.json')
    manifest = json.loads(manifest_bytes)
    identity = ('0.2.3-alpha.2', '24.22.3', 'ios-301a1e1f29c74d28e830930c')
    if manifest.get('schema') != 1 or tuple(manifest.get(k) for k in ('dshVersion','nodeVersion','runtimeVersion')) != identity:
        raise ValueError('runtime identity differs from reviewed iOS input')
    rows = manifest['files']
    paths = [row['path'] for row in rows]
    if not rows or paths != sorted(set(paths)) or names != ['manifest.json'] + ['files/' + name for name in paths]:
        raise ValueError('member set/order differs from manifest')
    all_paths = set(paths)
    for entry, row in zip(entries[1:], rows):
        name = row['path']
        if (not isinstance(name, str) or '\\' in name or '\0' in name or
            any(part in ('', '.', '..') for part in name.split('/')) or
            re.search(r'(\.node|\.so(\.[0-9]+)*|\.dylib)$', name, re.I)):
            raise ValueError('invalid payload path: ' + name)
        if any('/'.join(name.split('/')[:i]) in all_paths for i in range(1,len(name.split('/')))):
            raise ValueError('payload file/directory conflict')
        mode = entry.external_attr >> 16
        if entry.is_dir() or stat.S_ISLNK(mode) or entry.flag_bits & 1:
            raise ValueError('payload member is not ordinary data')
        data = archive.read(entry)
        if row['size'] != len(data) or row['sha256'] != hashlib.sha256(data).hexdigest():
            raise ValueError('payload hash/size differs: ' + name)
    if hashlib.sha256(manifest_bytes).hexdigest() != 'c0fc9823ac7bc74879fb200c57992fbeed52832f9db79e89f282c89a1d95a764':
        raise ValueError('manifest differs from reviewed artifact')
    if json.loads(archive.read('files/node_modules/@deepseek-ai/node-addon-system/package.json'))['version'] != '0.1.2':
        raise ValueError('flock source package identity differs')
    if json.loads(archive.read('files/runtime/ohos/node-version.json')) != identity[1]:
        raise ValueError('payload Node pin differs')
    if json.loads(archive.read('files/node_modules/@deepseek-ai/dsh/package.json'))['version'] != identity[0]:
        raise ValueError('payload DSH package differs')
    archive.read('files/node_modules/@deepseek-ai/node-addon-system/src/flock.c')

if __name__ == '__main__':
    verify_runtime(*sys.argv[1:])
PY_RUNTIME_INPUT
fi
if [[ "$VERIFY_ONLY" == 1 ]]; then
  [[ "$EXPLICIT" == 1 ]] || { printf 'Verification requires explicit runtime inputs\n' >&2; exit 1; }
  exit 0
fi
if [[ "$EXPLICIT" == 1 ]]; then
  NODE_VERSION=24.22.3
else
  NODE_VERSION="$("$PYTHON" -c 'import json, sys; print(json.load(open(sys.argv[1]))["nodeVersion"])' \
    "$ROOT/runtime/ohos/package/composition.json")"
fi
case "$NODE_VERSION" in
  24.22.1)
    NODE_MOBILE_URL=https://github.com/fogtape/nodejs-mobile/releases/download/v24.22.1-0/nodejs-mobile-ios-24.22.1-0.zip
    NODE_MOBILE_SHA256=3fa1b8fb0720768b01c2e0dae3a17e788476e8c1613a1d9a54e206793b45326e
    NODE_MOBILE_LAYOUT=framework-zip
    ;;
  24.22.3)
    # Run 46132412391 / artifact 15267986422; verified device + simulator slices.
    # GitHub artifact downloads require authentication. CI may provision this ZIP
    # separately and pass DSH_IOS_NODE_MOBILE_ARTIFACT; its hash is still mandatory.
    NODE_MOBILE_URL=https://api.github.com/repos/weishixiao/DSH-Ha/actions/artifacts/15267986422/zip
    NODE_MOBILE_SHA256=08b4a6a2c73d3ea8f8a7f4f8b87111f2ebe4dc410d6e29673318ade39f3a8d70
    NODE_MOBILE_TAR_SHA256=0a0660db1d5d6f0a6d9ad3f5a882282a9b8fe47b355577ba8ee650ad3ab40254
    NODE_MOBILE_LAYOUT=candidate-artifact
    ;;
  *) printf 'No pinned NodeMobile for %s\n' "$NODE_VERSION" >&2; exit 1 ;;
esac
ADDON_COMMIT=a58d3599a2e551d7d706d1ff796c9fd4bbaff63c
ADDON_URL="https://codeload.github.com/deepseek-ai/dsh-node-addon-require-builtin/tar.gz/$ADDON_COMMIT"
ADDON_SHA256=286616f15e4f12013988e45ad27a69b4968a9f059c8bd351e412505230577948

case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) NODE_DIST=node-v$NODE_VERSION-darwin-arm64; NODE_SHA256=${DSH_IOS_NODE_SHA256:-} ;;
  Darwin-x86_64) NODE_DIST=node-v$NODE_VERSION-darwin-x64; NODE_SHA256=${DSH_IOS_NODE_SHA256:-} ;;
  Linux-x86_64) NODE_DIST=node-v$NODE_VERSION-linux-x64; NODE_SHA256=${DSH_IOS_NODE_SHA256:-} ;;
  *) printf 'Unsupported build host: %s\n' "$(uname -sm)" >&2; exit 1 ;;
esac

"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || {
  printf 'prepare-engine needs python3 >= 3.11; set PYTHON to one\n' >&2
  exit 1
}
sha256() { shasum -a 256 "$1" | cut -d' ' -f1; }
fetch() { # url sha256 file
  if [[ ! -f "$3" || "$(sha256 "$3")" != "$2" ]]; then
    curl -fsSL --retry 3 -o "$3.partial" "$1"
    [[ "$(sha256 "$3.partial")" == "$2" ]] || {
      printf 'Checksum mismatch for %s\n' "$1" >&2
      exit 1
    }
    mv "$3.partial" "$3"
  fi
}

mkdir -p "$WORK"
# prepare-inputs.py compares paths lexically, so a ".." here would look inside the repository.
WORK="$(cd "$WORK" && pwd -P)"
STEP="$(mktemp -d "$WORK/run.XXXXXX")"
trap 'rm -rf "$STEP"' EXIT

# The host Node only composes the archive; nothing of it reaches the phone.
if [[ ! -x "$WORK/$NODE_DIST/bin/node" ]]; then
  curl -fsSL --retry 3 -o "$STEP/SHASUMS256.txt" "https://nodejs.org/dist/v$NODE_VERSION/SHASUMS256.txt"
  expected="$(awk -v name="$NODE_DIST.tar.gz" '$2 == name { print $1 }' "$STEP/SHASUMS256.txt")"
  [[ -n "$expected" && ( -z "$NODE_SHA256" || "$expected" == "$NODE_SHA256" ) ]] || {
    printf 'No checksum for %s\n' "$NODE_DIST" >&2
    exit 1
  }
  fetch "https://nodejs.org/dist/v$NODE_VERSION/$NODE_DIST.tar.gz" "$expected" "$WORK/$NODE_DIST.tar.gz"
  tar xzf "$WORK/$NODE_DIST.tar.gz" -C "$WORK"
fi
NODE="$WORK/$NODE_DIST/bin/node"
NPM="$WORK/$NODE_DIST/bin/npm"
export PATH="$WORK/$NODE_DIST/bin:$PATH"
# The composition pins its own npm, which isn't the one this Node ships with.
if [[ "$EXPLICIT" == 0 ]]; then
NPM_VERSION="$("$PYTHON" -c 'import json, sys; print(json.load(open(sys.argv[1]))["installation"]["npmVersion"])' \
  "$ROOT/runtime/ohos/package/composition.json")"
if [[ "$("$NPM" --version)" != "$NPM_VERSION" ]]; then
  "$NPM" install --prefix "$WORK/npm-$NPM_VERSION" --no-audit --no-fund "npm@$NPM_VERSION" >/dev/null
  NPM="$WORK/npm-$NPM_VERSION/node_modules/.bin/npm"
fi

fi

if [[ -n "${DSH_IOS_NODE_MOBILE_ARTIFACT:-}" ]]; then
  [[ "$(sha256 "$DSH_IOS_NODE_MOBILE_ARTIFACT")" == "$NODE_MOBILE_SHA256" ]] || {
    printf 'NodeMobile local artifact checksum mismatch\n' >&2
    exit 1
  }
  cp "$DSH_IOS_NODE_MOBILE_ARTIFACT" "$STEP/nodemobile.zip"
  NODE_MOBILE_ARCHIVE="$STEP/nodemobile.zip"
else
  fetch "$NODE_MOBILE_URL" "$NODE_MOBILE_SHA256" "$WORK/nodemobile-$NODE_VERSION.zip"
  NODE_MOBILE_ARCHIVE="$WORK/nodemobile-$NODE_VERSION.zip"
fi
fetch "$ADDON_URL" "$ADDON_SHA256" "$WORK/require-builtin.tar.gz"

if [[ "$EXPLICIT" == 0 ]]; then
# Input preparation refuses an existing directory and a path inside the repository.
"$PYTHON" -I -B "$ROOT/runtime/ohos/package/prepare-inputs.py" --target ohos \
  --node "$NODE" --npm "$NPM" --cache "$WORK/npm" --out "$STEP/inputs" >"$STEP/inputs.json" || {
  cat "$STEP"/inputs/*.stderr >&2 2>/dev/null || true
  exit 1
}

TOOLS="$STEP/build-tools"
mkdir -p "$TOOLS"
cp "$ROOT/runtime/ohos/node/build-tools/package.json" "$ROOT/runtime/ohos/node/build-tools/package-lock.json" "$TOOLS/"
(cd "$TOOLS" && "$NPM" ci --no-audit --no-fund --cache "$WORK/npm" >/dev/null)

# build-rg-regex resolves re2js next to itself and writes under its own build/, both gitignored.
PROCESS="$ROOT/runtime/ohos/process"
LINKED=""
if [[ ! -e "$PROCESS/node_modules" ]]; then
  ln -s "$STEP/inputs/process/node_modules" "$PROCESS/node_modules"
  LINKED="$PROCESS/node_modules"
fi
cleanup() {
  [[ -n "$LINKED" ]] && rm -f "$LINKED"
  rm -rf "$STEP"
}
trap cleanup EXIT
"$NODE" "$PROCESS/build-rg-regex.mjs" "$TOOLS" >/dev/null
REGEX="$(find "$PROCESS/build" -name 're2js-unicode.mjs' | head -1)"

"$PYTHON" -I -B "$ROOT/runtime/ohos/package/compose-runtime.py" --target ohos \
  --dsh-prefix "$STEP/inputs/dsh" --process-prefix "$STEP/inputs/process" \
  --target-report "$STEP/inputs/target-report.json" --prepared-inputs "$STEP/inputs/prepared-inputs.json" \
  --regex-artifact "$REGEX" --esbuild-prefix "$TOOLS" --imports-report "$STEP/imports.json" \
  --node "$NODE" --runtime-core "$ROOT/app/ohos/entry/src/main/ets/runtime/RuntimeCore.ets" \
  --out "$STEP/composed" --keep-expanded
"$PYTHON" -I -B "$ROOT/tooling/ios/specialize-runtime.py" \
  --expanded "$STEP/composed/expanded/dsh-runtime" --out "$STEP/ios-composed"
ARCHIVE="$STEP/ios-composed/runtime.zip"
[[ -f "$ARCHIVE" ]] || { printf 'Composition did not produce runtime.zip\n' >&2; exit 1; }

else
  ARCHIVE="$RUNTIME_ZIP"
fi

STAGE="$STEP/Engine"
mkdir -p "$STAGE/addons/flock" "$STAGE/addons/require-builtin"
cp "$ARCHIVE" "$STAGE/runtime.zip"
if [[ "$EXPLICIT" == 1 && "$(sha256 "$STAGE/runtime.zip")" != "$RUNTIME_SHA" ]]; then
  printf 'Runtime input changed during staging\n' >&2; exit 1
fi
if [[ "$NODE_MOBILE_LAYOUT" == framework-zip ]]; then
  (cd "$STAGE" && unzip -q "$NODE_MOBILE_ARCHIVE" 'NodeMobile.xcframework/*' 'include/*')
else
  mkdir -p "$STEP/nodemobile-candidate"
  unzip -q "$NODE_MOBILE_ARCHIVE" '_temp/NodeMobile-candidate.xcframework.tar.gz' \
    '_temp/nodemobile/notices/*' -d "$STEP/nodemobile-candidate"
  candidate="$STEP/nodemobile-candidate/_temp/NodeMobile-candidate.xcframework.tar.gz"
  [[ "$(sha256 "$candidate")" == "$NODE_MOBILE_TAR_SHA256" ]] || {
    printf 'NodeMobile candidate tar checksum mismatch\n' >&2
    exit 1
  }
  tar xzf "$candidate" -C "$STAGE" NodeMobile.xcframework include
  mkdir -p "$STAGE/notices/nodemobile"
  cp "$STEP/nodemobile-candidate/_temp/nodemobile/notices/"* "$STAGE/notices/nodemobile/"
fi
if [[ "$EXPLICIT" == 1 ]]; then
  "$PYTHON" - "$STAGE/runtime.zip" "$STAGE" "$STEP/node-version.json" <<'PY_STAGE'
import sys, zipfile
from pathlib import Path
with zipfile.ZipFile(sys.argv[1]) as archive:
    Path(sys.argv[2], 'addons/flock/flock.c').write_bytes(archive.read('files/node_modules/@deepseek-ai/node-addon-system/src/flock.c'))
    Path(sys.argv[3]).write_bytes(archive.read('files/runtime/ohos/node-version.json'))
PY_STAGE
else
  FLOCK="$STEP/inputs/dsh/node_modules/@deepseek-ai/node-addon-system"
  cp "$FLOCK/src/flock.c" "$STAGE/addons/flock/"
fi
tar xzf "$WORK/require-builtin.tar.gz" --strip-components=3 -C "$STAGE/addons/require-builtin" \
  "dsh-node-addon-require-builtin-$ADDON_COMMIT/packages/native"
# Build headers only, and an optional peer in the locks, so the install above leaves them out.
API="$STEP/node-addon-api"
mkdir -p "$API"
(cd "$API" && "$NPM" pack --silent --cache "$WORK/npm" node-addon-api@8.9.2 >/dev/null && tar xzf node-addon-api-8.9.2.tgz --strip-components=1)
"$PYTHON" -I -B -c '
import hashlib, json, sys
pins = json.load(open(sys.argv[1]))["nodeAddonApi"]["files"]
for name, expected in pins.items():
    if hashlib.sha256(open(sys.argv[2] + "/" + name, "rb").read()).hexdigest() != expected:
        sys.exit("node-addon-api differs from its pin: " + name)
' "$ROOT/runtime/ohos/native/loader/source-pins.json" "$API"
mkdir -p "$STAGE/addons/node-addon-api"
cp "$API"/*.h "$STAGE/addons/node-addon-api/"
if [[ "$EXPLICIT" == 1 ]]; then
  "$PYTHON" - "$STAGE/include/node/node_version.h" <<'PY_HEADERS'
import plistlib, re, sys
from pathlib import Path
header = Path(sys.argv[1])
engine = header.parents[2]
metadata = plistlib.loads((engine / 'NodeMobile.xcframework/Info.plist').read_bytes())
identifiers = {row['LibraryIdentifier'] for row in metadata['AvailableLibraries']}
for identifier in ('ios-arm64', 'ios-arm64-simulator'):
    if identifier not in identifiers or not (engine / 'NodeMobile.xcframework' / identifier / 'NodeMobile.framework/NodeMobile').is_file():
        sys.exit('NodeMobile device/simulator metadata or binary missing')
text = header.read_text()
for part, expected in [('MAJOR',24), ('MINOR',22), ('PATCH',3)]:
    found = re.findall(r'^#define\s+NODE_' + part + r'_VERSION\s+(\d+)\s*$', text, re.M)
    if found != [str(expected)]:
        sys.exit('NodeMobile header version differs from runtime input: ' + part)
PY_HEADERS
  "$PYTHON" -I -B "$ROOT/runtime/ohos/host/generate-node-version.py" --pin "$STEP/node-version.json" --output "$STAGE/include/dsh_node_version.h"
else
  "$PYTHON" -I -B "$ROOT/runtime/ohos/host/generate-node-version.py" --output "$STAGE/include/dsh_node_version.h"
fi
touch "$STAGE/.ready"

rm -rf "$OUT"
mkdir -p "$(dirname "$OUT")"
mv "$STAGE" "$OUT"
printf 'Engine prepared in %s\n' "$OUT"
