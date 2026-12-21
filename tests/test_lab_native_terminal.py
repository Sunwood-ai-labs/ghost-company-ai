"""Exercise the pinned library without a TUI, desktop process or login item."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.lab_native_terminal import exercise


class TerminalTest(unittest.TestCase):
    def test_requires_disposable_home(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_native_terminal(self):
        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "terminal")
        self.assertEqual(
            result["commands"], {"ghost": "ghost", "agent": "ghost", "agents": "agents"}
        )
        self.assertEqual(result["keys"], [["agent", "daily_budget"]] * 2)
        self.assertEqual(result["saved_budgets"], [12.5, 7.25])
        self.assertEqual(result["host"], [r"C:\Lab Apps\検証\the-harness.exe", "--host"])
        self.assertEqual(result["flags"], ["--data", "--home"])
        self.assertEqual(result["fallback"], ["-m", "harness.host.login", "run"])
