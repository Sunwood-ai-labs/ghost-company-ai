import asyncio
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.lab_native_activity_ui import exercise, permitted, validate


class ActivityTests(unittest.TestCase):
    def test_read_only(self):
        origin = "http://127.0.0.1:1234"
        request = SimpleNamespace(method="GET", url=origin + "/api/agent/calendar")
        self.assertTrue(permitted(request, origin))
        self.assertFalse(permitted(request, origin[:-1]))
        request.method = "POST"
        self.assertFalse(permitted(request, origin))

    def test_missing_refusal(self):
        done = {"title": "Sort sample", "start": 32400, "done": True, "refused": False}
        denied = {"title": "Denied sample", "start": 39600, "refused": False}
        with self.assertRaisesRegex(RuntimeError, "refused turn"):
            validate({"turns": [done, denied], "sleep": ["Asleep · 13:00–14:00"]}, 0)

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "dedicated runtime only")
    def test_activity(self):
        from ghostco.native import checked

        result = asyncio.run(exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))))
        self.assertTrue(result["stopped"])
        self.assertTrue(result["reload_match"])
        self.assertEqual(result["filters"], ["own", "owner", "sleep"])
        self.assertEqual(len(result["history"]["turns"]), 2)
        self.assertEqual(len(result["earlier"]["turns"]), 1)
