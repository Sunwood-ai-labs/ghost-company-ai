"""Offline trigger probes through the audited native child."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch


class NativeTriggersTest(unittest.TestCase):
    def test_requires_lab(self):
        from tools.lab_native_triggers import exercise

        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_triggers(self):
        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "triggers")
        self.assertEqual(result["catch_up_days"], {"once": 0, "daily": 15, "weekly": 14})
        self.assertEqual(result["next_days"], {"once": None, "daily": 16, "weekly": 21})
        self.assertEqual(result["owner_matches"], [False, False, False, True])
        self.assertEqual(result["removal_memory"], [False, True, False])
        self.assertEqual(result["selected"], [["maintenance"], ["dispatch"], ["stop"]])
