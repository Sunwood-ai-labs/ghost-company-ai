from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from tools.lab_natural import vote_for


class CrewLabTests(IsolatedAsyncioTestCase):
    async def test_crew_can_only_vote_for_the_expected_file(self):
        ticket = "01234abc"
        expected = "with open('timeout.txt', 'w', encoding='utf-8') as f:\n    f.write('30')"
        mm = object()
        post = {
            "message": f"承認待ち　Dev 確認\n!approve {ticket}\n!reject {ticket}",
            "props": {"ghostco_kind": "approval"},
        }

        async def vote(code, *, crew=True):
            files = AsyncMock(return_value=(code, "実行条件"))
            with (
                patch("tools.lab_natural.approval_files", files),
                patch("tools.drive_evidence.approval_files", files),
            ):
                return await vote_for(mm, post, crew=crew)

        self.assertEqual(await vote(expected), ticket)
        for bad in (
            expected.replace("30", "300"),
            expected.replace("timeout", "other"),
            expected + "\nprint(0)",
            expected.replace("'w'", "'a'"),
            expected.replace("timeout", "hello").replace("30", "テスト"),
        ):
            with self.subTest(code=bad), self.assertRaises(ValueError):
                await vote(bad)
        with self.assertRaises(ValueError):
            await vote(expected, crew=False)
