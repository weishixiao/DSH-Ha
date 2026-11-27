#!/usr/bin/env python3
"""Build a rootless helper Debian package from an already compiled iOS binary.

The resulting .deb is an unsigned package payload, not a signed app or a claim
that any particular jailbreak/bootstrap accepts or starts the LaunchDaemon.
"""
from __future__ import annotations

import argparse
import io
import pathlib
import re
import tarfile

PACKAGE = "dsh-ha-root-helper"
BINARY_PATH = "var/jb/usr/libexec/dsh-ha-root-helper"
PLIST_PATH = "var/jb/Library/LaunchDaemons/com.weishixiao.dsh-ha.root-helper.plist"


def _tar_bytes(files: list[tuple[str, bytes, int]]) -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz", format=tarfile.GNU_FORMAT) as archive:
        for name, content, mode in files:
            info = tarfile.TarInfo("./" + name)
            info.size = len(content)
            info.mode = mode
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = 0
            archive.addfile(info, io.BytesIO(content))
    return stream.getvalue()


def _ar_member(name: str, payload: bytes) -> bytes:
    if len(name) > 15 or "/" in name:
        raise ValueError(f"unsupported ar member name: {name}")
    header = f"{name}/".ljust(16) + "0".ljust(12) + "0".ljust(6) + "0".ljust(6) + "100644".ljust(8) + str(len(payload)).ljust(10) + "`\n"
    encoded = header.encode("ascii")
    if len(encoded) != 60:
        raise AssertionError("invalid ar header")
    return encoded + payload + (b"\n" if len(payload) % 2 else b"")


def build(binary: pathlib.Path, plist: pathlib.Path, output: pathlib.Path, version: str) -> pathlib.Path:
    if not re.fullmatch(r"[0-9]+(?:\.[0-9A-Za-z+~:-]+)*", version):
        raise ValueError("invalid Debian package version")
    if not binary.is_file() or binary.stat().st_size == 0:
        raise ValueError(f"compiled helper is missing or empty: {binary}")
    if not plist.is_file() or plist.stat().st_size == 0:
        raise ValueError(f"LaunchDaemon template is missing or empty: {plist}")
    if b"__DSH_HA_APP_BUNDLE__" not in plist.read_bytes():
        raise ValueError("LaunchDaemon template must retain its app-bundle install placeholder")
    data = _tar_bytes([
        (BINARY_PATH, binary.read_bytes(), 0o755),
        (PLIST_PATH, plist.read_bytes(), 0o644),
    ])
    control = (
        f"Package: {PACKAGE}\n"
        f"Version: {version}\n"
        "Architecture: iphoneos-arm64\n"
        "Maintainer: weishixiao\n"
        "Description: Rootless DSH-Ha helper (unsigned payload; installer configuration required)\n"
    ).encode("utf-8")
    control_archive = _tar_bytes([("control", control, 0o644)])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"!<arch>\n" + _ar_member("debian-binary", b"2.0\n") +
                       _ar_member("control.tar.gz", control_archive) + _ar_member("data.tar.gz", data))
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=pathlib.Path)
    parser.add_argument("--plist", required=True, type=pathlib.Path)
    parser.add_argument("--out", required=True, type=pathlib.Path)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    print(build(args.binary, args.plist, args.out, args.version))


if __name__ == "__main__":
    main()
