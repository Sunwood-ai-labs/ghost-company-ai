"""Opt-in real HTTP lifecycle regression for the offline native runtime."""

import asyncio
import os
import unittest
from pathlib import Path


class NativeIdleTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_concurrent_reads_idle_and_restart(self):
        from ghostco.native import checked
        from tools.lab_native_idle import exercise

        report = asyncio.run(exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))))
        self.assertEqual(report["clients"], 12)
        self.assertEqual(len(report["listen_backlog"]), 2)
        self.assertGreaterEqual(min(report["listen_backlog"]), 128)
        self.assertEqual(report["idle_limit"], 10)
        self.assertTrue(report["idle_exit"], report)
        self.assertGreaterEqual(report["elapsed"], 10)
        for key in ("duplicate_refused", "port_released", "identity_preserved"):
            self.assertTrue(report[key])
