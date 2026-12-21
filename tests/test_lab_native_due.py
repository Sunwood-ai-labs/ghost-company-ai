"""Run the real integration case only with an explicitly configured lab install."""

import os
import unittest
from unittest.mock import patch


class NativeDueTest(unittest.TestCase):
    def test_rejects_unisolated_home(self):
        from tools.lab_native_due import exercise

        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_one_local_turn(self):
        from pathlib import Path

        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "due")
        self.assertEqual(result["replies"], ["Local calendar receipt"])
        self.assertEqual(result["history"][0]["outcome"], "done")
        self.assertEqual(result["wake_counts"], [0, 1, 1, 1])
        self.assertEqual(result["model_turns"], 1)
        self.assertEqual(result["calendar_outcome"], result["replies"][0])
        self.assertGreater(result["cancelled_due_at"], result["due_at"])
        self.assertTrue(result["cancelled"])
