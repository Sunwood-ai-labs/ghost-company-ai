"""Exercise the pinned MCP transport, SDK and disposable task host offline."""

import os
import unittest
from pathlib import Path


@unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
class NativeMcpTest(unittest.TestCase):
    def test_stdio_run_task(self):
        from tools.lab_native_mcp import exercise

        results = exercise(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        self.assertEqual([r["chat_supplied"] for r in results], [False, True])
        for result in results:
            with self.subTest(chat=result["chat_supplied"]):
                self.assertEqual(result["server"], {"name": "the-harness", "version": "0.93.0"})
                self.assertEqual(result["protocol"], "2025-06-18")
                self.assertIn("run_task", result["tools"])
                self.assertNotIn("chat", result["tools"])
                schema = result["schema"]
                self.assertEqual(schema["required"], ["task"])
                self.assertFalse(schema["additionalProperties"])
                self.assertNotIn("chat", schema["properties"])
                self.assertEqual(schema["properties"]["budget"]["type"], "object")
                self.assertFalse(result["result"]["isError"], result["result"])
                reply = result["result"]["structuredContent"]
                self.assertTrue(reply["session"])
                self.assertTrue(reply["run"])
                self.assertEqual(reply["answer"], "maple")
                self.assertEqual(result["calls"], 1)
                (post,) = result["posts"]
                self.assertEqual(post["text"], "Return the word maple.")
                self.assertEqual(post["workspace"], "none")
                self.assertNotIn("chat", post)
                self.assertEqual(post["budget"], {"max_model_calls": 2, "max_wall_seconds": 8})
                errors = result["invalid"]
                self.assertTrue(all(item["isError"] for item in errors))
                self.assertEqual(
                    [item["content"][0]["text"] for item in errors],
                    ["budget must be an object"] * 3
                    + [
                        "give task (a non-empty string)",
                        "workspace must be the name of an installed workspace kind",
                    ],
                )
