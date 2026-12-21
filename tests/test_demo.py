"""Exercise the public demo through its real router and one-use local host."""

import asyncio
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ghostco.demo import Script, demo
from ghostco.model import Proposal


class DemoTests(unittest.IsolatedAsyncioTestCase):
    async def test_demo_approves_the_fixed_program_once(self):
        with tempfile.TemporaryDirectory() as parent, redirect_stdout(io.StringIO()) as messages:
            work = Path(parent) / "demo"
            await asyncio.wait_for(demo(work), 8)
            self.assertEqual(list(work.iterdir()), [work / "hello.txt"])
            self.assertEqual((work / "hello.txt").read_bytes(), "テスト".encode())
            self.assertIn("承認前のファイルは0件", messages.getvalue())
            self.assertIn("再配送での追加実行は0件", messages.getvalue())

    async def test_early_finish_without_approval_does_not_wait_for_a_vote(self):
        with (
            tempfile.TemporaryDirectory() as parent,
            redirect_stdout(io.StringIO()),
            patch.object(Script, "propose", AsyncMock(return_value=Proposal("回答のみ"))),
        ):
            work = Path(parent) / "demo"
            with self.assertRaisesRegex(RuntimeError, "承認依頼"):
                await asyncio.wait_for(demo(work), 4)
            self.assertFalse(list(work.iterdir()))
