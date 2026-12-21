import asyncio
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.lab_native_calendar_ui import CAL, exercise, permitted


class CalendarTests(unittest.TestCase):
    def test_exact_write(self):
        origin = "http://127.0.0.1:1234"
        expected = {"action": "remove", "id": "sample"}
        req = SimpleNamespace(
            method="POST", url=origin + CAL, post_data_json={"identity": "linden", **expected}
        )
        self.assertTrue(permitted(req, origin, expected))
        self.assertFalse(permitted(req, origin, {}))
        self.assertFalse(permitted(req, origin + "0", expected))
        for extra in (
            {"repeat": "daily"},
            {"identity": "maple"},
            {"id": "other"},
            {"action": "restore"},
        ):
            req.post_data_json = {"identity": "linden", **expected, **extra}
            self.assertFalse(permitted(req, origin, expected))

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "dedicated runtime only")
    def test_calendar(self):
        from ghostco.native import checked

        result = asyncio.run(exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))))
        self.assertTrue(result["stopped"])
        self.assertEqual(result["reloads"], ["created", "edited", "restored", "removed"])
