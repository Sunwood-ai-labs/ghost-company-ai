"""Opt in only with a dedicated, digest-checked native runtime."""

import asyncio
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.lab_native_panels import REASON, exercise, permitted


class NativePanelTests(unittest.TestCase):
    def test_deny_only(self):
        origin = "http://127.0.0.1:4123"
        data = {"id": "sample", "accept": False, "identity": "linden", "reason": REASON}
        request = SimpleNamespace(
            url=origin + "/api/agent/approvals", method="POST", post_data_json=data
        )
        self.assertTrue(permitted(request, origin, "sample"))
        self.assertFalse(permitted(request, origin, "other"))
        data["accept"] = True
        self.assertFalse(permitted(request, origin, "sample"))
        request.url = origin + "0/"
        self.assertFalse(permitted(request, origin, "sample"))

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_native_panels(self):
        from ghostco.native import checked

        root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        report = asyncio.run(exercise(root))
        self.assertEqual(
            report,
            {
                "chats": 2,
                "pending_before": 1,
                "pending_after": 0,
                "decision": "rejected",
                "waiter_confirmed": True,
                "unauthenticated": 401,
                "stopped": True,
                "frames": [],
            },
        )
