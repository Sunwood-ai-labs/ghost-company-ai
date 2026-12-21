"""Offline recovery with the pinned runtime and a simulated service boundary."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.lab_native_recovery import exercise


class RecoveryTest(unittest.TestCase):
    def test_requires_disposable_home(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_native_recovery(self):
        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "recovery")
        self.assertRegex(result["quarantined"], r"^life-state\.json\.corrupt\.\d{8}-\d{6}$")
        self.assertEqual(result["original_bytes"], len(b'{"truncated":'))
        self.assertEqual(result["diagnosis"], "rebuilt fixture state")
        self.assertEqual(result["fixture_restarts"], 3)
        self.assertEqual(result["recheck"], "deterministic")
        self.assertEqual(result["peer_files"], 3)
