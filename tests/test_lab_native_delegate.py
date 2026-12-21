"""Run the pinned worker and read back its parent notification."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch


class NativeDelegateTest(unittest.TestCase):
    def test_rejects_unisolated_home(self):
        from tools.lab_native_delegate import exercise

        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_worker_delivery(self):
        from ghostco.native import checked
        from tools.lab_native import library

        result = library(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), "delegate")
        self.assertEqual(result["parent"], "main")
        self.assertNotEqual(result["chat"], result["parent"])
        self.assertTrue(result["worker_id"] and result["job_id"] and result["receipt_id"])
        self.assertEqual(result["raw_evidence_ref"], "worker_evidence:" + result["receipt_id"])
        self.assertEqual((result["state"], result["exit_status"]), ("done", "completed"))
        self.assertIs(result["verified"], False)
        self.assertEqual(result["private_answer"], "Fixture identifier: cedar-4705")
        self.assertEqual(result["model_calls"], 1)
        self.assertEqual(result["nested_spawn"], "worker_cannot_spawn")
        self.assertEqual(result["shared_read"], "worker_evidence_denied")
