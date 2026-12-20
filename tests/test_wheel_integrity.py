import subprocess
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from tools.check_wheel import check


class WheelIntegrityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.wheel = self.root / "demo.whl"
        self.files = [
            ("ghostco/__init__.py", b"example"),
            ("ghostco/browser/a b.png", b"\x00\xff"),
            ("demo-1.dist-info/METADATA", b"version"),
        ]
        tracked = b""
        for name, data in self.files[:2]:
            path = self.root / "src" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            tracked += f"src/{name}\0".encode()
        self.git = self.enterContext(patch("tools.check_wheel.subprocess.check_output"))
        self.git.return_value = tracked

    def inspect(self, entries):
        with warnings.catch_warnings(), ZipFile(self.wheel, "w") as archive:
            warnings.simplefilter("ignore", UserWarning)
            for name, data in entries:
                archive.writestr(name, data)
        return check(self.root, self.wheel)

    def test_matching_package(self):
        (self.root / "src/ghostco/untracked").touch()
        self.assertEqual(self.inspect(self.files), [])

    def test_zero_filled_cache(self):
        name, data = self.files[1]
        errors = self.inspect([self.files[0], (name, bytes(len(data))), self.files[2]])
        self.assertIn(name, str(errors))

    def test_directory_entries(self):
        self.assertEqual(self.inspect([*self.files, ("ghostco/browser/", b"")]), [])
        self.assertTrue(self.inspect([*self.files, ("ghostco/extra/", b"")]))

    def test_missing(self):
        self.assertIn(self.files[1][0], str(self.inspect(self.files[:1])))

    def test_duplicate(self):
        for entry in self.files:
            with self.subTest(entry=entry):
                self.assertTrue(self.inspect([*self.files, entry]))

    def test_unexpected_files(self):
        for name in ("ghostco/extra", "other.py", "ghostco/sub.dist-info/x", "demo.dist-info"):
            with self.subTest(name=name):
                self.assertTrue(self.inspect([*self.files, (name, b"")]))

    def test_unsafe_paths(self):
        for name in (
            "../x",
            "/ghostco/x",
            "C:/ghostco/x",
            "demo.dist-info/../x",
            "demo.dist-info/./x",
            "demo.dist-info//x",
            "demo.dist-info/..\\x",
        ):
            with self.subTest(name=name):
                self.assertTrue(self.inspect([*self.files, (name, b"")]))

    def test_corrupt_zip(self):
        self.wheel.write_bytes(b"broken")
        self.assertTrue(check(self.root, self.wheel))

    def test_corrupt_metadata_crc(self):
        self.assertEqual(self.inspect(self.files), [])
        self.wheel.write_bytes(self.wheel.read_bytes().replace(b"version", b"xxxxxxx"))
        self.assertTrue(check(self.root, self.wheel))

    def test_missing_source(self):
        (self.root / "src/ghostco/__init__.py").unlink()
        self.assertTrue(self.inspect(self.files))

    def test_git_error(self):
        self.git.side_effect = subprocess.CalledProcessError(1, "git")
        self.assertTrue(self.inspect(self.files))

    def test_no_tracked_files(self):
        self.git.return_value = b""
        self.assertTrue(self.inspect(self.files[2:]))
