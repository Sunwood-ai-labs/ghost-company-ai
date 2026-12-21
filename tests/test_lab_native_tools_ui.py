import asyncio
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.lab_native_tools_ui import ACCESS, exercise, permitted


class NativeToolsTests(unittest.TestCase):
    def test_writes_are_scoped_to_expected_policy(self):
        origin = "http://127.0.0.1:4567"
        data = {"action": "set_mode", "identity": "linden", "mode": "selected"}
        req = SimpleNamespace(url=origin + ACCESS, method="POST", post_data_json=data)
        self.assertTrue(permitted(req, origin, data))
        self.assertFalse(permitted(req, origin, None))
        self.assertFalse(permitted(req, origin, dict(data, identity="maple")))
        req.url = origin + "/api/app/mcp"
        self.assertFalse(permitted(req, origin, data))
        req.method = "GET"
        self.assertFalse(permitted(req, origin[:-1], None))

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_bidirectional_access(self):
        from ghostco.native import checked

        root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        report = asyncio.run(exercise(root))
        self.assertTrue(report["stopped"])
        self.assertEqual(
            [(s["mode"], s["garden"]) for s in report["stages"]],
            [
                ("all", ["linden", "maple"]),
                ("all", ["maple"]),
                ("selected", ["maple"]),
                ("selected", []),
                ("selected", ["linden"]),
            ],
        )
