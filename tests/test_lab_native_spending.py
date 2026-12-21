"""Native spending checks require the isolated lab runner."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch


class SpendingTest(unittest.TestCase):
    def test_requires_disposable_home(self):
        from tools.lab_native_spending import exercise

        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_native_spending(self):
        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "spending")
        self.assertEqual(result["ranges"], {"today": [1, 2], "week": [2, 5], "month": [4, 17]})
        self.assertEqual(result["budget_usd"], [3, 6, 3])
        self.assertEqual(result["allowed"], {"own": False, "owner": True, "after_raise": True})
        self.assertEqual(
            result["proactive"],
            {"on": [True, True], "learn_only": [False, True], "off": [False, False]},
        )
        self.assertEqual(result["scopes"], ["muted", "world", "world"])
        self.assertEqual(result["basis_usd"], {"estimated": 2, "reported": 15})
        self.assertEqual(result["child_blocked_at_usd"], 2)
