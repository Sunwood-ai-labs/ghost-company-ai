"""Exercise the real upstream tree only in a dedicated, explicitly selected lab."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.lab_native_tree import exercise


class NativeTreeTest(unittest.TestCase):
    def test_missing_isolation(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    def test_data_outside_disposable_directory(self):
        paths = dict.fromkeys(("HOME", "USERPROFILE", "HARNESS_HOME"), str(Path.cwd()))
        paths["HARNESS_DATA"] = str(Path.cwd().parent)
        with (
            patch.dict(os.environ, paths, clear=True),
            self.assertRaisesRegex(ValueError, "disposable"),
        ):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_native_tree(self):
        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "tree")
        self.assertEqual(result["tree_format"], 8)
        self.assertEqual(
            result["planes"],
            dict.fromkeys(("safety", "context_assembly", "dispatch", "self_maintenance"), True),
        )
        self.assertEqual(
            result["reactions"],
            {
                "named": "named",
                "failed": "action_failed",
                "unknown": "action_failed",
                "approval": "approval_waiting",
            },
        )
        self.assertEqual(result["situation"], ["low_battery", None, None, "low_battery"])
        self.assertEqual(result["restored"], "lab_legacy")
        self.assertEqual(result["imported"], "lab_other")
        self.assertEqual(result["cdl_exports"], 2)
        self.assertEqual(result["invalid_cdl"], "E_UNKNOWN_CONTROLLER")
        self.assertEqual(result["policy"], "mute_sample_folder_changed")
        self.assertIs(result["enabled"], False)
