"""Exercise the upstream SDK only with an isolated lab install."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch


class NativeChatsTest(unittest.TestCase):
    def test_rejects_unisolated_home(self):
        from tools.lab_native_chats import exercise

        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_sdk_and_recovery(self):
        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "chats")
        self.assertEqual(result["unread"], [[2, 1], [0, 1]])
        self.assertEqual(result["owner_unread"], [2, 0])
        self.assertEqual(result["sleep_events"], ["asleep", "awake"])
        self.assertEqual(result["resumed"], 1)
        self.assertIn("left: past-message", result["summary"])
        self.assertEqual(result["compact"], {"before": 8, "after": 2, "scripted_calls": 1})
        self.assertTrue(result["model"])
        self.assertTrue(result["deleted"])
