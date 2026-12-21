import asyncio
import os
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from tools import lab_native_classify as lab


class ClassificationTests(unittest.TestCase):
    def test_rejects_swapped_answers_and_an_inaccurate_threshold(self):
        preference = {"tool": lab.MEMORY}
        trigger = {"tool": lab.RULE, "below": 17, "remind": "充電"}
        lab.check_decisions([preference, trigger])
        for answers in ([trigger, preference], [preference, {**trigger, "below": 15}]):
            with self.assertRaises(ValueError):
                lab.check_decisions(answers)

    def test_restricted_arguments(self):
        for doc in (
            {"tool": "shell"},
            {"tool": lab.MEMORY, "extra": 1},
            {"tool": lab.RULE, "below": True, "remind": "充電"},
            {"tool": lab.RULE, "below": 10, "remind": "other"},
        ):
            with self.assertRaises(ValueError):
                lab.arguments(doc, 1)
        self.assertEqual(lab.arguments({"tool": lab.MEMORY}, 1)["text"], lab.QUESTIONS[1])

    def test_receipt(self):
        data = {
            "model": lab.MODEL,
            "done": True,
            "prompt_eval_count": 20,
            "eval_count": 5,
            "message": {"role": "assistant", "content": '{"tool":"life__remember"}'},
        }
        self.assertEqual(lab.verify(data), {"tool": lab.MEMORY})
        for change in (
            {"model": "other"},
            {"done": False},
            {"eval_count": 0},
            {"message": dict(data["message"], tool_calls=[{}])},
        ):
            with self.assertRaises(ValueError):
                lab.verify(data | change)

    @unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_native_fixed_replies(self):
        from ghostco.native import checked

        root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        answer = AsyncMock(
            side_effect=[
                {"tool": lab.MEMORY},
                {"tool": lab.RULE, "below": 17, "remind": "充電"},
            ]
        )
        report = asyncio.run(lab.exercise(root, answer))
        self.assertEqual([c.args[0] for c in answer.await_args_list], list(lab.QUESTIONS))
        self.assertEqual(report["saved"][0], {"memory": lab.QUESTIONS[0]})
        self.assertEqual(report["saved"][1]["node"]["when"], {"fact": "battery", "below": 17})
