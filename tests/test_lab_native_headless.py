"""Pin what upstream run --json does with no terminal and no external model."""

import os
import unittest
from pathlib import Path


@unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
class NativeHeadlessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tools.lab_native_headless import exercise

        cls.results = exercise(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))

    def test_missing_workspace_requires_choice_before_model(self):
        result = self.results["missing"]
        self.assertEqual(result["status"], 2)
        self.assertEqual(result["calls"], 0)
        self.assertEqual(
            result["choice"], {"section": "session", "key": "environment", "per_conversation": True}
        )
        self.assertIsNone(result["answer"])

    def test_explicit_none(self):
        result = self.results["none"]
        self.assertEqual((result["status"], result["calls"], result["answer"]), (0, 1, "maple"))
        self.assertEqual(result["cells"], [])
        self.assertEqual(result["waiting"], [])
        self.assertEqual(result["confirmations"], [])

    def test_ordinary_outside_read_is_not_blocked(self):
        result = self.results["ordinary"]
        self.assertEqual((result["status"], result["calls"], result["answer"]), (0, 2, "maple"))
        self.assertEqual(result["cells"], ["ok"])
        self.assertTrue(result["marker_seen"])
        self.assertEqual(result["waiting"], [])
        self.assertEqual(result["confirmations"], [])
        self.assertEqual(result["permissions"], [])

    def test_sensitive_read_rejected_without_terminal(self):
        result = self.results["sensitive"]
        # The scripted final answer succeeds even though the read itself failed.
        self.assertEqual((result["status"], result["calls"], result["answer"]), (0, 2, "maple"))
        self.assertEqual(result["cells"], ["error"])
        self.assertFalse(result["marker_seen"])
        self.assertEqual(len(result["waiting"]), 1)
        self.assertTrue(result["waiting"][0])
        self.assertEqual(len(result["confirmations"]), 1)
        rejection = result["confirmations"][0]
        self.assertEqual(rejection["request_id"], result["waiting"][0])
        self.assertIs(rejection["accept"], False)
        self.assertIn("without a terminal", rejection["reason"])
        self.assertEqual(
            result["permissions"],
            [
                {
                    "action": "read",
                    "asked": True,
                    "allowed": False,
                    "sensitive": "credentials",
                    "level": "ask_each",
                }
            ],
        )
