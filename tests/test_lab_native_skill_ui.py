import asyncio
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.lab_native_skill_ui import LEARNED, NAME, NEW, OLD, exercise, permitted


class NativeSkillTests(unittest.TestCase):
    def test_only_expected_disposable_skill_actions(self):
        origin = "http://127.0.0.1:4567"
        data = {"action": "delete", "identity": "linden", "name": NAME}
        req = SimpleNamespace(url=origin + LEARNED, method="POST", post_data_json=data)
        self.assertTrue(permitted(req, origin, "delete"))
        for expected in (None, "diff", "install"):
            self.assertFalse(permitted(req, origin, expected))
        for field in ({"name": "other"}, {"identity": "maple"}, {"extra": True}):
            req.post_data_json = data | field
            self.assertFalse(permitted(req, origin, "delete"))
        req.post_data_json = data | {"action": "install"}
        self.assertFalse(permitted(req, origin, "install"))
        req.method = "GET"
        self.assertFalse(permitted(req, origin[:-1], None))

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_skill_diff_and_delete(self):
        from ghostco.native import checked

        report = asyncio.run(exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))))
        for case in report.values():
            self.assertTrue(case["stopped"])
            self.assertEqual(case["deleted"], NAME)
            self.assertEqual(case["uses"], 0)
            self.assertEqual(case["after_reload"], [])
        self.assertIn("+# " + NEW, report["initial"]["diff"])
        self.assertEqual(report["history"]["sources"], ["# " + OLD + "\n", "# " + NEW + "\n"])
        self.assertIn("-# " + OLD, report["history"]["diff"])
        self.assertIn("+# " + NEW, report["history"]["diff"])
        self.assertEqual(report["history"]["restored"], report["history"]["revisions"][0])
