"""Run only with an explicitly selected native lab."""

import os
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from tools.lab_native_inspection import check_paths, exercise


class InspectionTest(unittest.TestCase):
    def test_rejects_sibling_or_relative_homes(self):
        with tempfile.TemporaryDirectory() as folder:
            lab = Path(folder).resolve() / "lab"
            lab.mkdir()
            data = lab / "harness"
            packages = lab / "packages"
            data.mkdir()
            packages.mkdir()
            homes = {
                "HOME": str(lab),
                "USERPROFILE": str(lab),
                "HARNESS_HOME": str(packages),
                "HARNESS_DATA": str(data),
            }
            with chdir(lab), patch.dict(os.environ, homes):
                check_paths()
                for key in homes:
                    for outside in (folder, ".", "harness"):
                        with (
                            self.subTest(key=key, outside=outside),
                            patch.dict(os.environ, {key: outside}),
                            self.assertRaisesRegex(RuntimeError, "lab required"),
                        ):
                            check_paths()

    @unittest.skipUnless(
        os.name == "nt" and os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires Windows native lab"
    )
    def test_short_temp_alias(self):
        import ctypes

        with tempfile.TemporaryDirectory(prefix="native inspection temp ") as folder:
            buf = ctypes.create_unicode_buffer(1024)
            size = ctypes.windll.kernel32.GetShortPathNameW(folder, buf, len(buf))
            if not 0 < size < len(buf) or Path(buf.value) == Path(folder):
                self.skipTest("short file names disabled on this volume")
            self.assertTrue(Path(buf.value).samefile(folder))
            with patch.object(tempfile, "tempdir", buf.value):
                self.assertEqual(exercise(handoff=True)["receipts"], [0, 0, 1])

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_handoff(self):
        self.assertEqual(
            exercise(handoff=True),
            {
                "early": 0,
                "due": 1,
                "duplicates": 0,
                "inputs": 2,
                "volumes": 1,
                "results": [1, 2, 0],
                "receipts": [0, 0, 1],
            },
        )

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_one_shot(self):
        result = exercise()
        table = result.pop("table")
        self.assertIn("| 1 | 100.00 | 19.00 | 19.00% | 警告 |", table)
        self.assertIn("| 2 | 50.00 | 10.00 | 20.00% | 正常 |", table)
        self.assertEqual(
            table.splitlines()[-1], "合計 150.00 GiB、空き 29.00 GiB、警告 1 件（空き率 20% 未満）"
        )
        self.assertEqual(
            result,
            {
                "before": 0,
                "due": 1,
                "duplicates": 0,
                "next": 1,
                "after_cancel": 0,
                "other_hits": 0,
                "messages": 2,
                "pending": 1,
                "received": 1,
            },
        )
