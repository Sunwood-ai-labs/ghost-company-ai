"""AT-18. Owner DM only, real Router and Ledger, no external I/O."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from ghostco import workflow
from ghostco.config import Settings
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.names import Names
from ghostco.router import Router

EXAMPLES = Path(workflow.__file__).resolve().parents[2] / "examples"
BODY = "private-input-18"
RESULT = "private-result-18"


class RoleSelectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        workspace = base / "work"
        workspace.mkdir()
        cfg = Settings(base / "home", workspace, "site", "owner", "")
        self.db = Ledger(cfg.ledger)
        self.scope = Scope("site", "owner", "dm", "root")
        self.roster = base / "roster.json"
        self.roster.write_bytes((EXAMPLES / "roster.example.json").read_bytes())
        self.transport = Mock(bot_name="ghostbot", send=AsyncMock())
        self.browser = Mock(ask=AsyncMock(return_value=RESULT))
        self.model = AsyncMock()
        self.host = Mock()
        self.router = Router(
            cfg,
            self.db,
            self.host,
            self.model,
            self.transport,
            browser=self.browser,
            team=(self.roster, EXAMPLES / "checks.example.json"),
            names=Names(Research="スズ"),
        )
        self.addAsyncCleanup(self.router.close)
        # Stop unintended team work before it can open a Git workspace.
        self.team = self.enterContext(
            patch.object(workflow, "run_team", return_value=("FAILED", RESULT))
        )
        self.special = self.enterContext(
            patch.object(workflow, "run_special", wraps=workflow.run_special)
        )

    async def dispatch(self, prefix):
        async with asyncio.timeout(4):
            await self.router.handle(Post("root", "dm", "root", f"{prefix} {BODY}"))
            if self.router.active:
                await self.router.active.task
        self.assertTrue(self.transport.send.await_count)
        for call in self.transport.mock_calls:
            self.assertEqual(call[0], "send")
            self.assertEqual(call.args[:2], ("dm", "root"))
            self.assertFalse(call.kwargs.get("approval"))
        self.assertFalse(self.host.mock_calls)
        self.assertFalse(self.model.mock_calls)
        return "\n".join(c.args[2] for c in self.transport.send.await_args_list)

    async def rejected(self, prefix):
        reply = await self.dispatch(prefix)
        job = self.db.latest(self.scope)
        effects = (
            job.state if job else None,
            self.team.call_count,
            self.special.call_count,
            len(self.browser.mock_calls),
            BODY in reply or RESULT in reply,
        )
        self.assertEqual(
            effects, (None, 0, 0, 0, False), f"{prefix}: job/team/special/browser/echo={effects}"
        )
        self.assertNotIn(self.scope, self.router.threads)
        self.assertIn("作業は開始していません", reply)
        if "無効" not in reply:
            self.assertIn("1人", reply)
            self.assertIn("＠全員", reply)
        self.assertRegex(reply, "指名|指定|確認|無効|選ん|不明|見つか|使え|利用でき|候補|複数")

    async def test_unknown_english_role(self):
        await self.rejected("@Auditor")

    async def test_retired_name(self):
        await self.rejected("＠シオリ、")

    async def test_two_specialists(self):
        await self.rejected("@Research @QA")

    async def test_dev_must_not_override_qa(self):
        await self.rejected("@QA @Dev")

    async def test_custom_name_must_not_be_overridden_by_dev(self):
        await self.rejected("＠タクミ、＠すず、")

    async def test_team_and_qa_are_distinct_targets(self):
        await self.rejected("@all @QA")

    async def test_same_specialist_alias_is_unambiguous(self):
        await self.dispatch("@Research ＠すず")
        self.special.assert_awaited_once()
        self.assertEqual(self.special.await_args.args[-1], "research")
        self.team.assert_not_called()

    async def test_one_private_rejection_on_replay(self):
        await self.rejected("@dev @qa")
        await self.rejected("@dev @qa")
        self.transport.send.assert_awaited_once()

    async def test_disabled_research(self):
        roster = json.loads(self.roster.read_bytes())
        next(row for row in roster["employees"] if row["id"] == "Research")["enabled"] = False
        self.roster.write_text(json.dumps(roster), encoding="utf-8")
        await self.rejected("@Research")

    async def test_custom_name_direct_research(self):
        reply = await self.dispatch("＠すず、")
        self.assertEqual(self.db.latest(self.scope).state, "DONE")
        self.team.assert_not_called()
        self.special.assert_awaited_once()
        self.assertEqual(self.special.await_args.args[-1], "research")
        self.browser.select.assert_called_once_with("work")
        self.browser.ask.assert_awaited_once()
        self.assertEqual(self.browser.ask.await_args.args[1], BODY)
        self.assertIn(RESULT, reply)
