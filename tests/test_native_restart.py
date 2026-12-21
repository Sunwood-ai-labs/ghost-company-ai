"""Only unstarted, owner-verified DM questions survive a receiver restart."""

import asyncio
import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ghostco import native_inbox, native_waiting
from ghostco.config import Settings
from ghostco.host import Host
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Mattermost, Post
from ghostco.model import ModelConfig, Proposal
from ghostco.router import Router

OWNER, DM, ROOT, POST, CHANGE, SECOND = (c * 26 for c in "odrpce")
SCOPE = Scope("site", OWNER, DM, ROOT)
ROUTE = "ab" * 32
SECRET = "未公開の質問"
REVISED = "変更済みの質問"


class PendingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "jobs.db"
        self.now = 2000
        self.db = Ledger(self.path, lambda: self.now)
        self.first = self.db.receive_native(SCOPE, ROOT, "dev", ROUTE, root=True)
        self.waiting = self.db.receive_native(SCOPE, POST, "dev", ROUTE, root=False, waiting=SECRET)

    def test_recovery_preserves_only_unsent_and_scoped(self):
        db = Ledger(self.path, lambda: self.now)
        db.recover()
        self.assertEqual(db.get(self.first.job_id).state, "CANCELLED")
        (record,) = db.pending_native(SCOPE)
        self.assertEqual(record.job, self.waiting)
        for key in ("site", "owner", "root", "channel"):
            other = dataclasses.replace(SCOPE, **{key: "elsewhere"})
            self.assertEqual(db.pending_native(other), [])
            self.assertFalse(db.modify_native(other, self.waiting.job_id))
        self.assertTrue(record.matches(SCOPE, POST, SECRET))
        self.assertFalse(record.matches(SCOPE, CHANGE, SECRET))
        self.assertFalse(record.matches(SCOPE, POST, REVISED))
        self.assertFalse(db.modify_native(SCOPE, self.waiting.job_id, CHANGE, REVISED))
        self.assertEqual(db.import_posts(SCOPE.site, OWNER, [CHANGE]), 1)
        self.assertTrue(db.modify_native(SCOPE, self.waiting.job_id, CHANGE, REVISED))
        (new,) = db.pending_native(SCOPE)
        self.assertTrue(new.edited and new.matches(SCOPE, CHANGE, REVISED))
        for word in (SECRET, REVISED, OWNER, DM, ROOT, POST, CHANGE):
            self.assertNotIn(word.encode(), self.path.read_bytes())
        db.begin(self.waiting.job_id)
        db.recover()
        self.assertEqual(db.pending_native(SCOPE), [])
        self.assertEqual(db.get(self.waiting.job_id).state, "CANCELLED")

    def test_deadline_and_cancellation_preserved(self):
        second = self.db.receive_native(SCOPE, SECOND, "dev", ROUTE, root=False, waiting="次の質問")
        self.assertTrue(self.db.modify_native(SCOPE, second.job_id))
        self.assertEqual([r.job for r in self.db.pending_native(SCOPE)], [second, self.waiting])
        self.db.stop(second.job_id)
        self.db.recover()
        self.assertEqual([r.job for r in self.db.pending_native(SCOPE)], [self.waiting])
        self.now += 900
        self.db.recover()
        self.assertEqual(self.db.get(self.waiting.job_id).state, "EXPIRED")
        self.assertEqual(self.db.pending_native(SCOPE), [])
        self.assertFalse(self.db.modify_native(SCOPE, self.waiting.job_id))


class RestartTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        work = path / "work"
        work.mkdir()
        self.settings = Settings(path / "home", work, "site", OWNER, "")
        (self.settings.home / "native/runtime").mkdir(parents=True)
        self.db = Ledger(self.settings.ledger)
        host = Host(path / "host", unsafe_local=True)
        self.addCleanup(host.close)
        self.posts = {}
        self.dm = Mattermost("http://127.0.0.1:8000", OWNER, "fake")
        self.addAsyncCleanup(self.dm.close)

        async def fetch(path, body=None):
            if path == f"/posts/{ROOT}/thread":
                return {"posts": self.posts.copy()}
            return self.posts.get(path.split("/")[-1])

        self.dm._request = AsyncMock(side_effect=fetch)
        self.dm._private_target = AsyncMock()
        self.model = AsyncMock(spec=["config", "propose"])
        self.model.config = ModelConfig("http://localhost:1234/v1", "local")
        self.model.propose = AsyncMock(return_value=Proposal("回答"))
        self.router = Router(self.settings, self.db, host, self.model, self.dm)
        self.router.reply = AsyncMock(return_value=True)
        self.addAsyncCleanup(self.router.close)
        self.received = []

        async def answer(home, scope, role, text, reply):
            self.received.append(text)
            return "回答"

        self.enterContext(patch("ghostco.native_relay.turn", answer))
        self.enterContext(patch("ghostco.router.Run.say", AsyncMock()))
        await self.send(ROOT, "!ghost dev 最初")
        await self.finish()
        await self.send("a" * 26, "!ghost pause")
        self.item = await self.send(POST, SECRET)
        self.ref = native_waiting.reference(self.item)
        await self.send(CHANGE, "!ghost edit " + self.ref + " " + REVISED)

    async def send(self, pid, text):
        self.posts[pid] = {
            "id": pid,
            "channel_id": DM,
            "root_id": "" if pid == ROOT else ROOT,
            "message": text,
            "props": {},
            "type": "",
            "edit_at": 0,
            "delete_at": 0,
            "user_id": OWNER,
        }
        await self.router.handle(Post(pid, DM, ROOT, text))
        return self.db.latest(SCOPE)

    async def finish(self):
        await asyncio.wait_for(self.router.native.lines[SCOPE].task, 3)

    async def reboot(self):
        await self.router.native.close()
        self.db = Ledger(self.settings.ledger)
        self.db.recover()
        self.router.ledger = self.db
        self.router.native = native_inbox.Inbox(self.router)
        self.assertEqual(self.received, ["最初"])
        self.assertEqual(self.db.get(self.item.job_id).state, "RECEIVED")

    async def test_queue_reorders_and_resumes_after_explicit_owner_action(self):
        other = await self.send(SECOND, "次の質問")
        await self.send("b" * 26, "!ghost first " + native_waiting.reference(other))
        await self.reboot()
        await self.send("q" * 26, "!ghost queue")
        line = self.router.native.lines[SCOPE]
        self.assertTrue(line.paused)
        self.assertIsNone(line.task)
        self.assertEqual([r.job_id for r, _ in line.waiting], [other.job_id, self.item.job_id])
        self.dm._request.assert_not_called()
        await self.send("s" * 26, "!ghost send " + native_waiting.reference(other))
        await self.finish()
        self.assertEqual(self.received, ["最初", "次の質問"])
        await self.send("m" * 26, "!ghost resume")
        await self.finish()
        self.assertEqual(self.received, ["最初", "次の質問", REVISED])
        self.assertEqual(self.db.get(self.item.job_id).state, "DONE")
        self.assertEqual(self.db.pending_native(SCOPE), [])
        self.assertEqual(self.model.propose.await_count, 0)

    async def test_deleted_message_forbids_redispatch(self):
        await self.reboot()
        self.posts[CHANGE]["delete_at"] = 1
        await self.send("m" * 26, "!ghost resume")
        await self.finish()
        self.assertEqual(self.received, ["最初"])
        self.assertEqual(self.db.get(self.item.job_id).state, "FAILED")
        self.assertEqual(self.db.pending_native(SCOPE), [])

    async def test_same_id_different_content_forbids_redispatch(self):
        await self.reboot()
        self.posts[CHANGE]["message"] += "別の文"
        await self.send("m" * 26, "!ghost resume")
        await self.finish()
        self.assertEqual(self.received, ["最初"])
        self.assertEqual(self.db.get(self.item.job_id).state, "FAILED")

    async def test_changed_provider_forbids_redispatch(self):
        await self.reboot()
        self.model.config = ModelConfig("http://localhost:1234/v1", "new")
        await self.send("m" * 26, "!ghost resume")
        await self.finish()
        self.assertEqual(self.received, ["最初"])
        self.dm._request.assert_not_called()
        self.assertEqual(self.db.get(self.item.job_id).state, "FAILED")

    async def test_re_edit_after_restart_cannot_switch_the_selected_model(self):
        await self.reboot()
        self.model.config = ModelConfig("http://localhost:1234/v1", "new")
        await self.send("u" * 26, "!ghost edit " + self.ref + " 再編集")
        await self.send("m" * 26, "!ghost resume")
        await self.finish()
        self.assertEqual(self.received, ["最初"])
        self.dm._request.assert_not_called()
        self.assertEqual(self.db.get(self.item.job_id).state, "FAILED")

    async def test_foreign_owner_in_thread_cannot_replay(self):
        await self.reboot()
        self.posts[CHANGE]["user_id"] = "g" * 26
        await self.send("m" * 26, "!ghost resume")
        await self.finish()
        self.assertEqual(self.received, ["最初"])
        self.assertEqual(self.db.get(self.item.job_id).state, "FAILED")

    async def test_recovery_never_resends_when_the_owner_adds_a_message(self):
        await self.reboot()
        await self.send("u" * 26, "新しい相談")
        self.assertFalse(self.router.native.lines[SCOPE].task)
        self.assertEqual(self.received, ["最初"])
        self.assertEqual(self.router.reply.await_args.args[1], native_waiting.RESTARTED)
        self.assertEqual(len(self.db.pending_native(SCOPE)), 1)
        await self.send("m" * 26, "!ghost clear")
        self.dm._request.assert_not_called()
        self.assertEqual(self.db.pending_native(SCOPE), [])

    async def test_stop_after_restart_never_reads_source(self):
        await self.reboot()
        await self.send("z" * 26, "!stop")
        self.assertEqual(self.received, ["最初"])
        self.dm._request.assert_not_called()
        self.assertEqual(self.db.get(self.item.job_id).state, "CANCELLED")
        self.assertEqual(self.db.pending_native(SCOPE), [])
