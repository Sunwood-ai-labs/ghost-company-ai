"""Offline integration test for the official Rust launcher and a local CPython."""

import os
import unittest
from pathlib import Path


@unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
class LauncherTest(unittest.TestCase):
    def test_launcher(self):
        from tools.lab_native_launcher import exercise

        result = exercise(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        self.assertEqual(result["native"]["ghost"], result["native"]["agent"])
        self.assertEqual(result["native"]["ghost"]["exit"], 0)
        self.assertEqual(result["native"]["ghost"]["stdout"].split(), ["default", "default"])
        fixture = result["fixture"]
        self.assertEqual(fixture["default"]["argv"], ["日本語 と space", "", 'a"b'])
        self.assertEqual(fixture["default"]["exit"], 37)
        self.assertEqual(fixture["default"]["host"][1:], ["--host"])
        self.assertEqual(fixture["override"]["host"], ["指定 コマンド", "--host"])
        self.assertEqual(fixture["override"]["exit"], 37)
