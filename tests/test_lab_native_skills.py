"""Integration test for the disposable native skill source case."""

import os
import unittest
from pathlib import Path


class SkillSourcesTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_local_source(self):
        from ghostco.native import checked
        from tools.lab_native import library

        report = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "skills")
        self.assertEqual(report["probe"], ["packing"])
        self.assertEqual(report["after_probe"], [])
        self.assertEqual(report["added"], ["packing"])
        self.assertEqual(report["duplicate"], "source_exists")
        self.assertEqual(report["updated"], ["shipping"])
        self.assertEqual(report["read_back"], ["Pack by size.", "Ship by date."])
        self.assertEqual(report["pending_program"], "program.proposed.py")
        self.assertEqual(report["removed"], ["packing", "shipping"])
        self.assertEqual(report["after_remove"], [])
        self.assertEqual(report["missing"], "no_source")
