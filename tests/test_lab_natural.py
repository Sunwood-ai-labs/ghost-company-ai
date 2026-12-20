import unittest
from unittest.mock import AsyncMock, patch

from ghostco.drive import DriveError
from tools.lab_natural import REQUEST, vote_for


class NaturalLabTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    async def vote(source, *, reread=None):
        mm = object()
        post = {
            "message": "承認待ち　Dev 確認\n!approve aabbccdd\n!reject aabbccdd",
            "props": {"ghostco_kind": "approval"},
        }
        files = AsyncMock(side_effect=[(source, "実行条件"), (reread or source, "実行条件")])
        with (
            patch("tools.lab_natural.approval_files", files),
            patch("tools.drive_evidence.approval_files", files),
        ):
            return await vote_for(mm, post)

    async def test_only_concrete_effect_is_approved(self):
        self.assertNotIn("open(", REQUEST)
        self.assertNotIn("write_text", REQUEST)
        program = 'with open("hello.txt", "w", encoding="utf-8") as f:\n    f.write("テスト")'
        self.assertEqual(await self.vote(program), "aabbccdd")
        for change in [
            program.replace("hello", "other"),
            program.replace("テスト", "他"),
            program + "\nprint(1)",
            "# coding: utf-8\n" + program,
            "pass",
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                await self.vote(change)

        with self.assertRaises(DriveError):
            await self.vote(program, reread=program.replace("hello", "other"))
