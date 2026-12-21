"""Paired offline checks for the synthetic refund correction."""

import os
import unittest
from pathlib import Path

from tools import lab_native_correction as correction
from tools import lab_native_outcomes as lab


class OutcomesTest(unittest.TestCase):
    def test_held_out_and_redacted(self):
        for rows, _ in lab.CASES.values():
            self.assertNotEqual(list(rows), correction._ROWS)
            self.assertNotEqual(list(rows), [(450, 50), (600, 120)])
        flags = dict.fromkeys(lab.CASES, False)
        records = lab.records({"before": flags, "after": flags})
        self.assertEqual(len(records), 14)
        self.assertEqual(len({row["attempt"] for row in records}), 10)
        for row in records:
            self.assertEqual(set(row), {"date", "role", "issue", "attempt", "corrected"})
            self.assertIn(row["date"], lab.DAYS)
            self.assertEqual((row["role"], row["issue"]), ("qa", "missing_check"))
            self.assertRegex(row["attempt"], r"^a0000(0[1-9]|10)$")
            self.assertIs(row["corrected"], False)

    def test_wrong_no_refund_total_counts_once_even_if_replayed(self):
        clean = dict.fromkeys(lab.CASES, False)
        before = lab.measure(lambda rows: sum(sale - refund for sale, refund in rows))
        self.assertEqual(before, clean)
        after = {**clean, "no_refund": True}
        summary = lab.compare({"before": before, "after": after})
        self.assertEqual(summary["after"]["false_positives"], 1)
        self.assertEqual(summary["after"]["correction_count"], 1)
        self.assertEqual(summary["after"]["uncorrected"], 4)
        self.assertEqual(summary["before"]["correction_count"], 0)

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_admitted_fix_and_revocation(self):
        from ghostco.native import checked

        report = lab.exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])))
        self.assertTrue(report["reviewed_revision"])
        self.assertTrue(report["revoked_call_rejected"])
        self.assertFalse(report["available_after_removal"])
        self.assertEqual(
            report["observed"]["before"],
            {
                "no_refund": False,
                "multiple_no_refunds": False,
                "partial": True,
                "full": True,
                "mixed": True,
            },
        )
        self.assertEqual(report["observed"]["after"], dict.fromkeys(lab.CASES, False))
        for phase, expected in (("before", 3), ("after", 0)):
            counts = report["comparison"][phase]
            self.assertEqual(counts["input_rows"], 7)
            self.assertEqual(counts["duplicate_rows"], 2)
            self.assertEqual(counts["attempt_count"], 5)
            self.assertEqual(counts["correction_count"], expected)
            self.assertEqual(counts["uncorrected"], 5 - expected)
            self.assertEqual(counts["no_refund_controls"], 2)
            self.assertEqual(counts["false_positives"], 0)
