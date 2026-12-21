"""Real receipt handling and inference boundaries for room consultation."""

import asyncio
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from ghostco import meeting
from ghostco.config import Settings
from ghostco.drive import Revision
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import Proposal
from ghostco.office import Office
from ghostco.router import Router

OWNER, BOT, ROOM, ROOT = (x * 26 for x in "obcr")
ROLES = ("Research", "Dev", "QA")
DOC = "受付を3階に変更しました。".encode()
REF = "〔展示会／当日.md／v1〕"


class DiscussionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        settings = Settings(base / "state", base, "lab", OWNER, "")
        self.db = Ledger(settings.ledger)
        self.scope = Scope("lab", OWNER, ROOM, ROOT)
        self.host, self.model, self.chat, self.speakers = Mock(), Mock(), Mock(), Mock()
        self.chat.bot_name = "coordinator"
        self.chat.validate_room = AsyncMock(return_value=True)
        self.chat.announce = AsyncMock()
        self.speakers.aliases = {"devuser": "dev"}
        self.speakers.respond = AsyncMock()
        self.stored = Revision(
            "1" * 32,
            ROOM,
            "展示会",
            "当日.md",
            OWNER,
            hashlib.sha256(DOC).hexdigest(),
            1,
            len(DOC),
            123,
        )
        self.drive = AsyncMock()
        self.drive.list.return_value = [self.stored]
        self.drive.read.return_value = DOC
        self.chat.room_drive = AsyncMock(return_value=self.drive)
        self.model.propose = AsyncMock(return_value=Proposal("受付に案内板を置きましょう。"))
        ids = dict(zip(ROLES, (k * 26 for k in "xyz"), strict=True))
        self.office = Office({ROOM: ("P", (OWNER, BOT, *ids.values()))}, self.db, "lab", OWNER, ids)
        examples = Path(__file__).resolve().parents[1] / "examples"
        self.router = Router(
            settings,
            self.db,
            self.host,
            self.model,
            self.chat,
            team=(examples / "roster.example.json", examples / "checks.example.json"),
            office=self.office,
            speakers=self.speakers,
        )
        self.addAsyncCleanup(self.router.close)

    async def request(self, text, ident="p", root=ROOT):
        await self.router.handle(Post(ident * 26, ROOM, root, text, office=True))
        if self.router.active:
            await asyncio.wait_for(self.router.active.task, 3)
        self.chat.send.assert_not_called()
        self.chat.open_topic.assert_not_called()
        self.host.prepare.assert_not_called()
        self.host.execute.assert_not_called()

    async def test_route_switch_does_not_forward_prior_discussion(self):
        self.router.harnesses = Mock()
        reg = self.router.harnesses.snapshot.return_value
        reg.client.return_value = self.model
        reg.target.return_value = "initial"
        reg.label.return_value = "same-label"
        await self.request("@シオリ 相談です。連絡会の会場は？")
        self.assertEqual(self.model.propose.await_count, 1)
        await self.request("@シオリ 相談 会場名だけお願いします。", "u")
        self.assertIn("受付に案内板", self.model.propose.await_args.args[1][0]["content"])
        reg.target.return_value = "switched"
        await self.request("@シオリ 相談 次の行事は？", "v")
        self.assertEqual(self.model.propose.await_count, 3)
        self.assertNotIn("受付に案内板", self.model.propose.await_args.args[1][0]["content"])

    async def test_parallel_read_only_and_scoped_followup(self):
        arrived = asyncio.Event()
        logs = []

        async def answer(_instructions, messages, *, report):
            self.assertTrue(report)
            self.assertEqual([m["role"] for m in messages], ["user"])
            logs.append(messages[0]["content"])
            if len(logs) == 3:
                arrived.set()
            await asyncio.wait_for(arrived.wait(), 1.5)
            return Proposal("準備案" + str(len(logs)))

        self.model.propose.side_effect = answer
        await self.request("@みんな 相談 " + REF + " 当日の準備は？")
        self.assertEqual(len(logs), 3)
        self.assertEqual(
            [c.kwargs.get("citation") for c in self.speakers.respond.await_args_list],
            [self.stored, None, None],
        )
        self.assertTrue(all(DOC.decode() in s and "当日.md" not in s for s in logs))
        self.drive.read.assert_awaited_once_with(self.stored)
        self.assertEqual(
            [a.args[:3] for a in self.speakers.respond.await_args_list],
            [(role, ROOM, ROOT) for role in ROLES],
        )
        self.chat.announce.assert_not_called()
        self.assertIsNone(self.db.latest(self.scope))
        self.assertEqual(self.db.latest(meeting.budget_scope(self.scope)).calls, 3)
        await self.request("@みんな 相談 " + REF + " 当日の準備は？")
        self.assertEqual(len(logs), 3)
        await self.request("@シオリ 相談 別案は？", "s")
        self.assertEqual(len(logs), 4)
        self.assertIn("準備案", logs[-1])
        self.assertNotIn(DOC.decode(), logs[-1])
        await self.request("@devuser discuss Another option?", "t", "w" * 26)
        self.assertEqual(len(logs), 5)
        self.assertNotIn("準備案", logs[-1])
        self.assertEqual(self.drive.read.await_count, 1)

    async def test_followup_arrives_before_ack_of_last_visible_contribution(self):
        visible, acknowledged = asyncio.Event(), asyncio.Event()

        async def respond(role, *args, **kwargs):
            if role == "QA":
                visible.set()
                await asyncio.wait_for(acknowledged.wait(), 2)

        self.speakers.respond.side_effect = respond
        await self.router.handle(
            Post("p" * 26, ROOM, ROOT, "@みんな 相談 会場はどこ？", office=True)
        )
        first = self.router.active.task
        await asyncio.wait_for(visible.wait(), 2)
        follow = Post("s" * 26, ROOM, ROOT, "@ミオ 相談 今の提案の要点は？", office=True)
        delivery = asyncio.create_task(self.router.handle(follow))
        await asyncio.sleep(0)
        acknowledged.set()
        await asyncio.wait_for(asyncio.gather(first, delivery), 2)
        if self.router.active:
            await asyncio.wait_for(self.router.active.task, 2)
        self.chat.announce.assert_not_called()
        self.assertEqual(self.model.propose.await_count, 4)
        self.assertIn("受付に案内板", self.model.propose.await_args.args[1][0]["content"])
        self.assertEqual(self.speakers.respond.await_args.args[:3], ("QA", ROOM, ROOT))
        await self.router.handle(follow)
        self.assertEqual(self.model.propose.await_count, 4)
        self.host.execute.assert_not_called()

    async def pending_last_reply(self, *, fail=False):
        visible, acknowledged = asyncio.Event(), asyncio.Event()

        async def respond(*args, **kwargs):
            visible.set()
            await asyncio.wait_for(acknowledged.wait(), 3)
            if fail:
                raise RuntimeError("unknown delivery result")

        self.speakers.respond.side_effect = respond
        post = Post("p" * 26, ROOM, ROOT, "@シオリ 相談 会場はどこ？", office=True)
        await self.router.handle(post)
        await asyncio.wait_for(visible.wait(), 2)
        return self.router.active.task, acknowledged

    async def send_followup(self, *, root=ROOT):
        post = Post("s" * 26, ROOM, root, "@シオリ 相談 もう一度教えて", office=True)
        await self.router.handle(post)

    async def test_delayed_ack_does_not_hold_other_threads_or_cancel_first_send(self):
        first, acknowledged = await self.pending_last_reply()
        await asyncio.wait_for(self.send_followup(root="t" * 26), 0.5)
        self.chat.announce.assert_awaited_once()
        self.assertFalse(first.done())
        acknowledged.set()
        await asyncio.wait_for(first, 1)
        self.model.propose.assert_awaited_once()

    async def test_timeout_keeps_delivery_alive_without_replaying_the_followup(self):
        first, acknowledged = await self.pending_last_reply()
        await asyncio.wait_for(self.send_followup(), 2)
        self.assertFalse(first.done())
        self.chat.announce.assert_awaited_once()
        acknowledged.set()
        await asyncio.wait_for(first, 1)
        await self.send_followup()
        self.model.propose.assert_awaited_once()
        self.assertIsNone(self.router.active)

    async def test_lost_membership_while_waiting_blocks_followup(self):
        first, acknowledged = await self.pending_last_reply()
        delivery = asyncio.create_task(self.send_followup())
        await asyncio.sleep(0)
        self.chat.validate_room.return_value = False
        acknowledged.set()
        await asyncio.wait_for(asyncio.gather(first, delivery), 2)
        self.model.propose.assert_awaited_once()
        self.chat.announce.assert_not_awaited()
        self.assertIsNone(self.router.active)

    async def test_room_pause_while_waiting_blocks_followup(self):
        first, acknowledged = await self.pending_last_reply()
        delivery = asyncio.create_task(self.send_followup())
        await asyncio.sleep(0)
        self.office.pause(ROOM, True)
        acknowledged.set()
        await asyncio.wait_for(asyncio.gather(first, delivery), 2)
        self.model.propose.assert_awaited_once()
        self.assertIn("停止中", self.chat.announce.await_args.args[2])
        self.assertIsNone(self.router.active)

    async def test_failed_final_delivery_does_not_trigger_a_new_model_call(self):
        first, acknowledged = await self.pending_last_reply(fail=True)
        delivery = asyncio.create_task(self.send_followup())
        await asyncio.sleep(0)
        acknowledged.set()
        await asyncio.wait_for(asyncio.gather(first, delivery), 2)
        self.model.propose.assert_awaited_once()
        self.speakers.respond.assert_awaited_once()
        self.assertEqual(self.router.meetings.history(self.scope, "Research"), ())
        self.assertIsNone(self.router.active)

    async def test_missing_malformed_or_private_file_is_not_a_work_request(self):
        for i, ref in enumerate(
            [
                "〔展示会／当日.md／v2〕",
                "〔展示会／当日.exe／v1〕",
                "〔展示会／当日.md／v0〕",
                "〔展示会／当日.md／v1",
                REF + REF,
                "[file:1234]",
                "〔A／B／C.txt／v1〕",
            ]
        ):
            await self.request("@all discuss " + ref + " What next?", str(i))
        self.drive.read.assert_not_awaited()
        self.model.propose.assert_not_awaited()
        self.speakers.respond.assert_not_awaited()

    async def test_deny_secrets_and_unsafe_answers(self):
        self.drive.read.return_value = b"api_key=hidden"
        await self.request("@みんな 相談 " + REF + " 良い案をください")
        self.model.propose.assert_not_awaited()
        for i, bad in enumerate(
            [
                Proposal("OK", "print(1)"),
                Proposal("@all 返信"),
                Proposal("!approve 00001111"),
                Proposal("https://example.com"),
                Proposal("a" * 301),
                Proposal("番号はdeadbeefです"),
            ]
        ):
            self.model.propose.return_value = bad
            await self.request("@dev discuss proposal", str(i))
        self.assertEqual(self.model.propose.await_count, 6)
        self.speakers.respond.assert_not_awaited()
        self.assertFalse(any("hidden" in str(m) for m in self.chat.announce.await_args_list))

    async def test_recheck_before_sending_and_no_implicit_retry(self):
        async def changed(*args, **kwargs):
            self.chat.validate_room.return_value = False
            return Proposal("提案")

        self.model.propose.side_effect = changed
        await self.request("@シオリ 相談 どう思う？")
        self.chat.validate_room.return_value = True
        await self.request("@シオリ 相談 どう思う？")
        self.model.propose.assert_awaited_once()
        self.speakers.respond.assert_not_awaited()
        self.assertEqual(self.router.meetings.history(self.scope, "Research"), ())

    async def test_stop_does_not_redirect_to_a_private_thread(self):
        started = asyncio.Event()

        async def wait(*args, **kwargs):
            started.set()
            await asyncio.wait_for(asyncio.Event().wait(), 4)

        self.model.propose.side_effect = wait
        await self.router.handle(
            Post("w" * 26, ROOM, ROOT, "@みんな 相談 案をください", office=True)
        )
        await asyncio.wait_for(started.wait(), 2)
        await self.request("!stop", "s")
        self.assertIsNone(self.router.active)
        self.speakers.respond.assert_not_awaited()
        self.assertEqual(self.db.latest(meeting.budget_scope(self.scope)).state, "CANCELLED")
