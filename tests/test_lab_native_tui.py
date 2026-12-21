"""Native keyboard dispatch and rendered identity picker, using synthetic data."""

import os
import unittest
from unittest.mock import patch

from tools.lab_native_tui import child, exercise


class NativeTuiTest(unittest.TestCase):
    def test_requires_disposable_home(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            self.assertRaisesRegex(ValueError, "disposable home"),
        ):
            child()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_aliases_open_and_cancel_same_picker(self):
        result = exercise()
        self.assertEqual(list(result), ["/ghost", "/agent"])
        self.assertEqual(result["/ghost"], result["/agent"])
        for entry in result.values():
            self.assertEqual(
                entry["reads"],
                [
                    "/api/app/settings",
                    "/api/agent/identities",
                    "/api/agent/state?identity=linden",
                ],
            )
            for part in ("Ghost Bots", "linden", "Garden sample", "esc back"):
                self.assertIn(part, entry["screen"])
