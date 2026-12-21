"""Offline probe of the pinned TaskRun and Life entry points."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch


class NativeTasksTest(unittest.TestCase):
    def test_rejects_unisolated_home(self):
        from tools.lab_native_tasks import exercise

        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_tasks(self):
        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "tasks")
        self.assertEqual(result["stdout"], ["subtotal=42", "total=47"])
        self.assertEqual(result["turns"], [["answer", "Total 47"], ["done", None]])
        self.assertTrue(result["steered"])
        self.assertEqual(result["model_calls"], 4)
        self.assertEqual(result["worker_parent"], "main")
        self.assertFalse(result["worker_started"])
        self.assertEqual((result["worker_job"], result["worker_mode"]), ("delegated", "plan"))
