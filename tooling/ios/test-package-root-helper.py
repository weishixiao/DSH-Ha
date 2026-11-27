#!/usr/bin/env python3
"""Portable structural tests for the unsigned root-helper Debian packager."""
from __future__ import annotations

import io
import pathlib
import tempfile
import tarfile
import unittest

from importlib.util import module_from_spec, spec_from_file_location

SCRIPT = pathlib.Path(__file__).with_name("package-root-helper.py")
spec = spec_from_file_location("package_root_helper", SCRIPT)
assert spec and spec.loader
packager = module_from_spec(spec)
spec.loader.exec_module(packager)


def ar_members(data: bytes) -> dict[str, bytes]:
    if not data.startswith(b"!<arch>\n"):
        raise AssertionError("not an ar archive")
    result = {}
    offset = 8
    while offset < len(data):
        header = data[offset:offset + 60]
        if len(header) != 60 or header[58:60] != b"`\n":
            raise AssertionError("invalid ar member header")
        name = header[:16].decode("ascii").rstrip("/ ")
        size = int(header[48:58].decode("ascii").strip())
        offset += 60
        result[name] = data[offset:offset + size]
        offset += size + (size % 2)
    return result


class PackageRootHelperTest(unittest.TestCase):
    def test_builds_unsigned_deb_with_fixed_rootless_paths_and_modes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            binary, plist, output = root / "helper", root / "helper.plist", root / "helper.deb"
            binary.write_bytes(b"compiled fixture")
            plist.write_text("<plist>__DSH_HA_APP_BUNDLE__</plist>", encoding="utf-8")
            packager.build(binary, plist, output, "1.4.0")

            members = ar_members(output.read_bytes())
            self.assertEqual(members["debian-binary"], b"2.0\n")
            with tarfile.open(fileobj=io.BytesIO(members["control.tar.gz"])) as archive:
                control = archive.extractfile("./control")
                assert control
                metadata = control.read().decode()
            self.assertIn("Package: dsh-ha-root-helper\n", metadata)
            self.assertIn("Architecture: iphoneos-arm64\n", metadata)
            with tarfile.open(fileobj=io.BytesIO(members["data.tar.gz"])) as archive:
                payloads = {member.name.removeprefix("./"): member for member in archive.getmembers()}
                self.assertEqual(set(payloads), {packager.BINARY_PATH, packager.PLIST_PATH})
                self.assertEqual(payloads[packager.BINARY_PATH].mode & 0o777, 0o755)
                self.assertEqual(payloads[packager.PLIST_PATH].mode & 0o777, 0o644)
                binary_member = archive.extractfile(payloads[packager.BINARY_PATH])
                plist_member = archive.extractfile(payloads[packager.PLIST_PATH])
                assert binary_member and plist_member
                self.assertEqual(binary_member.read(), b"compiled fixture")
                self.assertIn(b"__DSH_HA_APP_BUNDLE__", plist_member.read())

    def test_requires_explicit_installed_app_path_template(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            binary, plist = root / "helper", root / "helper.plist"
            binary.write_bytes(b"compiled fixture")
            plist.write_text("<plist/>", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "app-bundle install placeholder"):
                packager.build(binary, plist, root / "helper.deb", "1.4.0")

    def test_rejects_missing_binary_and_malformed_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)
            binary, plist = root / "helper", root / "helper.plist"
            plist.write_text("<plist>__DSH_HA_APP_BUNDLE__</plist>", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing or empty"):
                packager.build(binary, plist, root / "helper.deb", "1.4.0")
            binary.write_bytes(b"compiled fixture")
            with self.assertRaisesRegex(ValueError, "invalid Debian package version"):
                packager.build(binary, plist, root / "helper.deb", "bad version")


if __name__ == "__main__":
    unittest.main()
