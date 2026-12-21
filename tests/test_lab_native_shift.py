"""Fail if a model turn is missed, duplicated or routed to the wrong employee."""

import asyncio
import os
import unittest
from pathlib import Path

from tools.lab_native_shift import endpoint, exercise, verify


class ShiftTests(unittest.TestCase):
    def test_model_receipt_rejects_missing_usage_and_wrong_model(self):
        data = {
            "model": "probe:1",
            "done": True,
            "message": {"role": "assistant", "content": '{"answer":"7"}'},
            "prompt_eval_count": 25,
            "eval_count": 2,
        }
        self.assertEqual(verify(data, "probe:1"), ("7", 25, 2))
        for patch in (
            {"model": "other"},
            {"done": False},
            {"message": {"role": "assistant", "content": "7"}},
            {"message": {"role": "assistant", "content": '{"answer":"7 units"}'}},
            {"message": {"role": "assistant", "content": '{"answer":"7","extra":0}'}},
            {"message": {"role": "assistant", "content": '{"answer":7}'}},
            {"eval_count": 0},
            {"prompt_eval_count": True},
            {"message": {"role": "assistant", "content": "7", "tool_calls": [{}]}},
        ):
            with self.assertRaises(ValueError):
                verify(data | patch, "probe:1")
        for value in (
            "http://example.org:1234",
            "http://127.0.0.1:10000/foo",
            "http://user@127.0.0.1:15",
            "http://[::1]:1234",
        ):
            with self.assertRaises(ValueError):
                endpoint(value)

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "dedicated runtime only")
    def test_shift_with_fixed_replies_checks_calendar_and_commons(self):
        from ghostco.native import checked

        calls = []

        async def answer(role, prompt):
            calls.append((role, prompt))
            return ["7", "28", "19", "8", "NG", "9"][len(calls) - 1]

        root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        result = asyncio.run(exercise(root, answer))
        self.assertEqual(
            [c[0] for c in calls], ["timer", "sales", "stock", "buyer", "check", "desk"]
        )
        self.assertEqual(result["roles"], 5)
        self.assertEqual(result["staff"], 17)
        self.assertEqual(result["shortfall"], 9)
        self.assertEqual(result["wake_counts"], [0, 1, 1])
        self.assertEqual(result["history"], 1)
        self.assertGreaterEqual(result["started"], result["due"])
        self.assertEqual(result["messages"], 7)
