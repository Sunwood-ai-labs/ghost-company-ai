"""GB-63 source retirement and reactivation, with a disposable native service."""

import os
import unittest
from pathlib import Path


class NativeMigrationTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_live_source_retirement(self):
        from ghostco.native import checked
        from tools.lab_native_migration import exercise

        report = exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])))
        self.assertEqual(
            report,
            {
                "paused_in_host": True,
                "old_alive": False,
                "unregistered": True,
                "resolution_refused": True,
                "resumed_in_host": True,
                "new_alive": True,
                "new_paused": False,
                "same_fingerprint": True,
            },
        )
