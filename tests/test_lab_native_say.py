import os
import unittest

from tools.lab_native_say import exercise


@unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
class SayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = exercise()

    def test_cli_sdk_cli_and_separate_dialogue_histories(self):
        self.assertEqual(self.report["turns"], 10)
        self.assertEqual(self.report["sdk"], 4)
        self.assertEqual(self.report["legacy"], 1)
        self.assertEqual(self.report["prior_turns"], [0, 1, 2, 0, 0, 3, 4, 0, 1, 5])

    def test_other_identity_gets_no_system_history(self):
        self.assertNotIn(4, self.report["cross_session_system"])

    def test_other_profile_gets_no_system_history_even_with_identical_names(self):
        shared = self.report["cross_session_system"]
        self.assertTrue(shared[3])  # Same profile and identity, separate session.
        self.assertNotIn(7, shared)
        self.assertNotIn(8, shared)
        self.assertFalse(
            {"prompt-QV7", "reply-ZK7", "prompt-QV8", "reply-ZK8"} & set(shared.get(9, []))
        )
