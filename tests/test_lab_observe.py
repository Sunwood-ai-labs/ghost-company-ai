import sys
import tempfile
import unittest
from pathlib import Path

from tools.lab_observe import ConversationCheck, observe_conversation, observe_directory


class LabCheckTests(unittest.IsolatedAsyncioTestCase):
    def test_followup_requires_original_input(self):
        first = {"role": "user", "content": "独自の依頼"}
        later = [
            {"role": "assistant", "content": "提案"},
            {"role": "user", "content": "実行結果"},
            {"role": "user", "content": "先ほど作成したファイルの名前を教えて"},
        ]
        check = ConversationCheck()
        check.inspect([first])
        check.inspect([dict(first, content="別の依頼"), *later])
        self.assertFalse(check.included)
        check.inspect([first, *later])
        self.assertTrue(check.included)
        self.assertNotIn(first["content"], repr(check))

    async def test_external_targets_are_rejected(self):
        with self.assertRaises(ValueError):
            async with observe_conversation("https://example.invalid/v1"):
                self.fail("unexpected relay")

    @unittest.skipUnless(sys.platform == "linux", "inotify is Linux-only")
    def test_detect_even_a_transient_write(self):
        with tempfile.TemporaryDirectory() as d, observe_directory(Path(d)) as confirm:
            confirm()
            path = Path(d) / "transient"
            path.write_text("temporary")
            path.unlink()
            self.assertEqual(list(Path(d).iterdir()), [])
            with self.assertRaises(ValueError):
                confirm()
