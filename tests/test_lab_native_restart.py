"""Opt-in interruption and operator recovery against an offline native host."""

import asyncio
import os
import unittest
from pathlib import Path


class NativeRestartTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_interrupted_console_and_explicit_restart(self):
        from ghostco.native import checked
        from tools.lab_native_restart import exercise

        report = asyncio.run(exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))))
        self.assertEqual(report["stale_status"], "stopped")
        self.assertEqual(report["old_key_status"], 401)
        for key in ("interrupted", "identity_preserved", "clean_stop", "ports_released"):
            self.assertTrue(report[key])
