"""Opt-in HTTP owner dialogue on the pinned disposable native runtime."""

import os
import unittest
from pathlib import Path


class NativeHttpChatTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_owner_dialogue(self):
        from ghostco.native import checked
        from tools.lab_native_http_chat import exercise

        report = exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])))
        self.assertEqual(
            report,
            {
                "unauthorized": [401, 401, 401],
                "owner_turns": 2,
                "same_records": True,
                "prior_turn_in_context": True,
                "isolated_listing": True,
                "listener_closed": True,
                "home_removed": True,
            },
        )
