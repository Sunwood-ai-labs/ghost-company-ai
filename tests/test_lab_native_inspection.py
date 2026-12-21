"""Run only with an explicitly selected native lab."""

import os
import unittest

from tools.lab_native_inspection import exercise


class InspectionTest(unittest.TestCase):
    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_handoff(self):
        self.assertEqual(
            exercise(handoff=True),
            {
                "early": 0,
                "due": 1,
                "duplicates": 0,
                "inputs": 2,
                "volumes": 1,
                "results": [1, 2, 0],
                "receipts": [0, 0, 1],
            },
        )

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_one_shot(self):
        result = exercise()
        table = result.pop("table")
        self.assertIn("| 1 | 100.00 | 19.00 | 19.00% | 警告 |", table)
        self.assertIn("| 2 | 50.00 | 10.00 | 20.00% | 正常 |", table)
        self.assertEqual(
            table.splitlines()[-1], "合計 150.00 GiB、空き 29.00 GiB、警告 1 件（空き率 20% 未満）"
        )
        self.assertEqual(
            result,
            {
                "before": 0,
                "due": 1,
                "duplicates": 0,
                "next": 1,
                "after_cancel": 0,
                "other_hits": 0,
                "messages": 2,
                "pending": 1,
                "received": 1,
            },
        )
