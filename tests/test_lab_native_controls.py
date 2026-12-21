"""Isolated probes against an explicitly configured, pinned native checkout."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.lab_native_controls import exercise


class ControlsTest(unittest.TestCase):
    def test_requires_disposable_home(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_native_controls(self):
        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "controls")
        self.assertEqual(result["registered"], ["folder", "browser", "desktop"])
        self.assertEqual(result["quiet_seconds"], 2)
        self.assertTrue(result["takeover"])
        self.assertEqual(result["active_tool_users"], [["two"], ["one"], []])
        self.assertEqual(result["desktop"], [False, True])
        self.assertEqual(result["states"], ["rejected", "cancelled"])
        self.assertEqual(result["timeout_seconds"], 60)
        self.assertEqual(result["after_cursor"], ["limit", "failed", "login"])
