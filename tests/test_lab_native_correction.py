"""Run the integration case only with an explicitly configured native installation."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from tools import lab_native_correction as lab


class CorrectionTest(unittest.TestCase):
    def test_process_boundary(self):
        cmd = [sys.executable, "-E", "-s", "check.py"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            child = root / "test"
            child.mkdir()
            lab._allow(root, cmd, child)
            for args, cwd in (
                (cmd, root.parent),
                (cmd, child / ".."),
                (cmd, None),
                (cmd + ["extra"], child),
                (["python", "check.py"], child),
            ):
                with self.assertRaises(RuntimeError):
                    lab._allow(root, args, cwd)

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_native_correction(self):
        from ghostco.native import checked
        from tools.lab_native import library

        report = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "correction")
        self.assertEqual(report["before"], 2000)
        self.assertEqual(report["red"], "AssertionError: refund omitted")
        self.assertTrue(report["green"])
        self.assertFalse(report["available_pending"])
        self.assertEqual(report["after"], 1800)
        self.assertEqual(report["second_invoice"], 880)
        self.assertFalse(report["available_after_removal"])
        self.assertTrue(report["cached_call_rejected"])
