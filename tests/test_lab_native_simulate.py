"""Regression checks for native Simulate. The real browser test is opt-in."""

import asyncio
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.lab_native_simulate import EVENTS, exercise, permitted


class SimulateTests(unittest.TestCase):
    def test_only_synthetic_simulation_posts(self):
        origin = "http://127.0.0.1:4219"
        url = origin + "/api/agent/tree"
        data = {"identity": "linden", "action": "simulate", "event": EVENTS[0], "facts": None}
        req = SimpleNamespace(url=url, method="POST", post_data_json=data)
        self.assertTrue(permitted(req, origin))
        for change in ({"action": "edit"}, {"identity": "maple"}, {"event": {}}, {"chat": "other"}):
            req.post_data_json = data | change
            self.assertFalse(permitted(req, origin))
        req.post_data_json = data
        req.url = origin + "/api/agent/chat"
        self.assertFalse(permitted(req, origin))
        req.method = "GET"
        req.url = origin + "0/"
        self.assertFalse(permitted(req, origin))

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires isolated native lab")
    def test_native_simulation(self):
        from ghostco.native import checked

        root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        report = asyncio.run(exercise(root))
        owner, folder = report["cases"]
        self.assertEqual(owner["predicted"], "LLM")
        self.assertEqual(owner["primary"], "owner_message")
        self.assertIn("root › dispatch › owner_message", owner["paths"])
        self.assertEqual(folder["predicted"], "0-LLM")
        self.assertIsNone(folder["primary"])
        self.assertNotIn("root › dispatch › owner_message", folder["paths"])
        self.assertFalse(report["execution_attempted"])
        self.assertTrue(report["idle_before_and_after"])
        self.assertTrue(report["stopped"])
        self.assertEqual(owner["inspected_nodes"], ["owner_message"])
        self.assertEqual(folder["inspected_nodes"], [], "previous rule shown for an empty result")
