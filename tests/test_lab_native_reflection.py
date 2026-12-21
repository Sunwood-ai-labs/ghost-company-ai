"""Integration test against an explicitly configured, pinned native checkout."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch


class ReflectionTest(unittest.TestCase):
    def test_rejects_unisolated_home(self):
        from tools.lab_native_reflection import exercise

        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_native_reflection(self):
        from ghostco.native import checked
        from tools.lab_native import library

        root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        result = library(root, "reflection")
        self.assertEqual(result["history"], [["turn", False], ["turn", True], ["asleep", False]])
        self.assertEqual(result["proposal"], ["memory", "practice", "reaction"])
        self.assertEqual(result["practice"], ["practise: sort samples"])
        self.assertEqual(result["memory"], "Sort by date")
        self.assertEqual(result["summary_copies"], 2)
        self.assertIn("Sort sample", result["summary"])
        self.assertEqual(result["model_calls"], 1)
        self.assertEqual(result["policy_replay"], {"matched": 3, "agreed": 2, "ok": False})
        self.assertEqual(
            result["visible"],
            {
                "off": False,
                "on": True,
                "review_first": True,
                "frozen": True,
                "replay_always": True,
            },
        )
        self.assertEqual(result["undone"], "sample")
