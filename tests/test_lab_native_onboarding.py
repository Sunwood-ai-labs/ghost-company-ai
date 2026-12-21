"""Run the pinned first-run flow in the native lab's audited child."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.lab_native_onboarding import exercise


class OnboardingTest(unittest.TestCase):
    def test_requires_disposable_home(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_model_step(self):
        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "onboarding")
        success = result["success"]
        self.assertEqual(success["events"], ["probe", "methods", "menu", "device", "probe"])
        self.assertEqual(success["errors"], ["not_signed_in"])
        self.assertEqual(success["visits"], 1)
        self.assertEqual(success["returned"], "acp:fixture-success")
        self.assertEqual(success["chosen"], "acp:fixture-success")
        self.assertEqual(success["saved"], ["acp:fixture-success"])
        for case, events, errors in (
            ("denied", ["methods", "menu", "device"], ["not_signed_in", "sign_in_failed"]),
            ("cancel", ["methods", "menu"], ["not_signed_in"]),
            ("empty", ["methods"], ["not_signed_in"]),
            ("quota", [], ["plan_limit"]),
        ):
            with self.subTest(case=case):
                row = result[case]
                self.assertEqual(row["events"], ["probe", *events])
                self.assertEqual(row["errors"], errors)
                self.assertEqual(row["visits"], 2)
                self.assertIsNone(row["returned"])
                self.assertIsNone(row["chosen"])
                self.assertEqual(row["saved"], [])
