"""Reject optimistic or ambiguous quantities in the live office rehearsal."""

import unittest

from tools.lab_native_office import RULE, quantity, review, shortage


class RentalTests(unittest.TestCase):
    def test_unambiguous_counts(self):
        self.assertEqual(quantity("１２台。"), 12)
        self.assertEqual(quantity("0"), 0)
        for bad in (
            "1 or 2",
            "12台ではない",
            "0台、後で12台",
            "1.5",
            "-2",
            "08",
            "合格",
            "12\n8",
            "9999",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                quantity(bad)

    def test_rejected_report_and_actual_rule(self):
        self.assertIn("現在の検品合格は8台", review(12, 8))
        self.assertIn("12台が検品に合格済み", review(12, 8))
        text = shortage(19, 13, 7, RULE)
        self.assertIn(RULE, text)
        self.assertIn("必要19台、検品合格13台、入荷予定7台", text)
        self.assertNotIn("6台", text)
