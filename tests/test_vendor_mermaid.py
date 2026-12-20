"""Offline tests with synthetic npm archives."""

import base64
import contextlib
import gzip
import hashlib
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import vendor_mermaid as vendor

JS = b"/*!\nThird-party notices for mermaid\n*/\nvar mermaid={};"
LICENSE = b"MIT License\r\nCopyright example\r\n"
MEMBERS = [("package/dist/mermaid.min.js", JS), ("package/LICENSE", LICENSE)]


class TestVendorMermaid(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = self.root / "fixture.tgz"
        self.directory = self.root / "src/ghostco/browser/vendor"
        self.js = self.directory / "mermaid.min.js.gz"
        self.license = self.directory / "MERMAID-LICENSE.txt"
        self.args = [str(self.archive), "--root", str(self.root)]

    def fixture(self, members=MEMBERS):
        with tarfile.open(self.archive, "w:gz") as archive:
            for name, data in members:
                entry = tarfile.TarInfo(name)
                if data is None:
                    entry.type = tarfile.SYMTYPE
                    entry.linkname = "../other"
                    archive.addfile(entry)
                else:
                    entry.size = len(data)
                    archive.addfile(entry, io.BytesIO(data))
        digest = hashlib.sha512(self.archive.read_bytes()).digest()
        return patch.object(vendor, "SRI", "sha512-" + base64.b64encode(digest).decode())

    def run_cli(self, *options):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return vendor.main(self.args + list(options))

    def test_check_then_create_and_verify(self):
        with self.fixture(MEMBERS + [("package/ignored", b"skip")]):
            self.assertEqual(self.run_cli(), 1)
            self.assertFalse(self.directory.exists())
            self.assertEqual(self.run_cli("--write"), 0)
            self.assertEqual(set(self.directory.iterdir()), {self.js, self.license})
            data = self.js.read_bytes()
            self.assertEqual(data[:10], bytes.fromhex("1f 8b 08 00 00 00 00 00 02 ff"))
            self.assertEqual(gzip.decompress(data), JS)
            self.assertEqual(self.license.read_bytes(), LICENSE)
            self.assertEqual(self.run_cli(), 0)
            with patch.object(Path, "mkdir", side_effect=AssertionError):
                self.assertEqual(self.run_cli("--write"), 0)

    def test_mismatch_prevents_partial_creation(self):
        with self.fixture():
            self.directory.mkdir(parents=True)
            self.license.write_bytes(b"keep")
            self.assertEqual(self.run_cli("--write"), 1)
            self.assertEqual(self.license.read_bytes(), b"keep")
            self.assertFalse(self.js.exists())

    def test_sri_checked_before_parsing(self):
        with self.fixture():
            self.archive.write_bytes(self.archive.read_bytes() + b"tampered")
            with patch.object(tarfile, "open", side_effect=AssertionError):
                self.assertEqual(self.run_cli("--write"), 1)
            self.assertFalse(self.directory.exists())

    def test_invalid_members(self):
        for members in (
            MEMBERS[:1],
            MEMBERS + MEMBERS[:1],
            [MEMBERS[0], ("package/LICENSE", None)],
            [MEMBERS[0], ("package/LICENSE", b"x" * 131073)],
        ):
            with self.subTest(count=len(members)), self.fixture(members):
                self.assertEqual(self.run_cli("--write"), 1)
                self.assertFalse(self.directory.exists())
