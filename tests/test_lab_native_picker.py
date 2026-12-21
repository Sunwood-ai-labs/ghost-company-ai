"""Opt-in native Chrome picker test and offline request policy checks."""

import asyncio
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.lab_native_picker import CHATS, A, B, exercise, permitted


class NativePickerTests(unittest.TestCase):
    def test_only_switch_a_to_beta(self):
        origin = "http://127.0.0.1:4123"
        ids = {A: "first", B: "second"}
        body = {
            "identity": "linden",
            "action": "model",
            "chat": "first",
            "model": "beta",
            "effort": None,
            "model_options": None,
        }

        def allowed(path=CHATS, method="POST", data=body, host=origin):
            request = SimpleNamespace(url=host + path, method=method, post_data_json=data)
            return permitted(request, origin, ids, "beta")

        self.assertTrue(allowed())
        self.assertTrue(allowed("/api/agent/opened", data={"identity": "linden", "chat": "second"}))
        for change in (
            {"chat": "second"},
            {"action": "delete"},
            {"model": "other"},
            {"identity": "maple"},
            {"text": "send"},
        ):
            self.assertFalse(allowed(data={**body, **change}))
        self.assertFalse(allowed(host=origin + "0", method="GET"))
        self.assertFalse(allowed("/api/app/models/catalog?refresh=true", "GET"))
        self.assertFalse(allowed("/api/agent/send"))
        self.assertFalse(allowed(method="DELETE"))

    @unittest.skipUnless(
        os.getenv("GHOSTCO_NATIVE_LAB_HOME") and os.getenv("GHOSTCO_BROWSER_CHANNEL") == "chrome",
        "requires dedicated native lab and Chrome",
    )
    def test_native_picker(self):
        from ghostco.native import checked

        root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        result = asyncio.run(exercise(root))
        self.assertTrue(result["stopped"])
        self.assertEqual(result["unauthenticated"], 401)
        switched = {A: "beta-local", B: "alpha-local"}
        self.assertEqual(
            result["api"],
            {
                "before": {A: "alpha-local", B: "alpha-local"},
                "saved": switched,
                "reloaded": switched,
            },
        )
