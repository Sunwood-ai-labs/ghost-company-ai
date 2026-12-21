"""Use the verified native runtime in the audited, disposable lab child."""

import os
import unittest
from pathlib import Path


@unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
class RoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from ghostco.native import checked
        from tools.lab_native import library

        root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        cls.result = library(root, "routing")

    def test_each_member_can_receive_a_named_wake(self):
        self.assertEqual(self.result["room"], "desk")
        rounds = self.result["rounds"]
        self.assertEqual([r["target"] for r in rounds], ["research", "build", "check"])
        self.assertEqual(len({r["message"] for r in rounds}), 3)
        for row in rounds:
            self.assertEqual(
                row["receivers"][row["target"]],
                {"addressed": True, "decisions": ["named"], "jobs": 1, "llm_wakes": 1, "calls": 1},
            )

    def test_both_bystanders_record_the_event_without_starting_work(self):
        for row in self.result["rounds"]:
            self.assertEqual(set(row["receivers"]), {"research", "build", "check"})
            for name, receipt in row["receivers"].items():
                if name != row["target"]:
                    with self.subTest(target=row["target"], bystander=name):
                        self.assertEqual(
                            receipt,
                            {
                                "addressed": False,
                                "decisions": ["commons_sidebar_quiet"],
                                "jobs": 0,
                                "llm_wakes": 0,
                                "calls": 0,
                            },
                        )
