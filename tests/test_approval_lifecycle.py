"""AT-04 through AT-06 with real local execution and a virtual ledger clock."""

import asyncio
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ghostco.config import Settings
from ghostco.host import Host
from ghostco.ledger import Ledger
from ghostco.mattermost import Post
from ghostco.model import Proposal
from ghostco.router import Router

CODE = "with open('marker', 'ab') as f: f.write(b'once')"


class ApprovalLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.work = root / "work"
        self.work.mkdir()
        settings = Settings(root / "home", self.work, "site", "owner", "")
        self.now = 1000
        self.db = Ledger(settings.ledger, clock=lambda: self.now)
        self.host = Host(settings.home / "host", unsafe_local=True)
        self.addCleanup(self.host.close)
        self.launch = self.enterContext(patch.object(self.host, "_launch", wraps=self.host._launch))
        self.execute = self.enterContext(
            patch.object(self.host, "execute", wraps=self.host.execute)
        )
        self.dm = AsyncMock()
        self.model = AsyncMock()
        self.router = Router(settings, self.db, self.host, self.model, self.dm)
        self.addAsyncCleanup(self.router.close)

    async def start(self, offset=0):
        ticket = asyncio.get_running_loop().create_future()

        async def send(channel, root, text, *, approval=False):
            if approval:
                ticket.set_result(text.split("!approve ")[1].splitlines()[0])

        async def propose(*args, **kwargs):
            if self.model.propose.await_count == 1:
                self.now += offset
                return Proposal("marker", CODE)
            return Proposal("report")

        self.dm.send.side_effect = send
        self.model.propose.side_effect = propose
        await self.router.handle(Post("root", "dm", "root", "依頼"))
        self.run = self.router.active
        self.token = await asyncio.wait_for(ticket, 3)
        self.run_id = self.run.pending.request.run_id
        self.assertEqual(self.job().state, "WAITING")
        self.assert_idle()

    def job(self):
        return self.db.get(self.run.job_id)

    async def vote(self, pid, verb="approve", channel="dm", root="root"):
        await self.router.handle(Post(pid, channel, root, f"!{verb} {self.token}"))

    def assert_idle(self):
        self.execute.assert_not_called()
        self.launch.assert_not_called()
        self.assertEqual(list(self.work.iterdir()), [])

    def assert_once(self):
        self.execute.assert_awaited_once()
        self.launch.assert_awaited_once()
        self.assertEqual(self.host.lookup(self.run_id).state, "DONE")
        marker = self.work / "marker"
        self.assertEqual(list(self.work.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"once")

    async def ordered_votes(self, first, second):
        await self.start()
        await self.vote("first", first)
        await self.vote("second", second)
        await asyncio.wait_for(self.run.task, 5)
        for pid, verb in (("first", first), ("second", second), ("new1", first), ("new2", second)):
            await self.vote(pid, verb)

    async def test_approve_first(self):
        await self.ordered_votes("approve", "reject")
        self.assert_once()

    async def test_reject_first(self):
        await self.ordered_votes("reject", "approve")
        self.assertEqual(self.host.lookup(self.run_id).state, "CANCELLED")
        self.assert_idle()

    async def test_wrong_scope_and_binding_leave_original_pending(self):
        await self.start()
        for key in ("site", "owner"):
            with (
                self.subTest(key=key),
                patch.object(
                    self.router, "settings", replace(self.router.settings, **{key: "other"})
                ),
            ):
                await self.vote(key)
                self.assert_idle()
        for key in ("channel", "root"):
            with self.subTest(key=key):
                await self.vote(key, **{key: "other"})
                self.assert_idle()
        pending = self.run.pending
        with patch.object(self.run, "job_id", "other"):
            await self.vote("job")
            self.assert_idle()
        for key in ("run_id", "request_id", "code", "context"):
            req = pending.request
            changed = replace(req, **{key: getattr(req, key) + " "})
            with self.subTest(key=key), patch.object(pending, "request", changed):
                await self.vote(key)
                self.assertEqual(self.job().state, "WAITING")
                self.assert_idle()
        await self.vote("cleanup", "reject")
        await asyncio.wait_for(self.run.task, 5)
        self.assert_idle()

    async def test_host_rechecks_code_after_vote(self):
        execute = self.host.execute
        states = []

        async def changed(req, timeout):
            result = await execute(replace(req, code=CODE + " "), timeout)
            states.append(result.state)
            return result

        with patch.object(self.host, "execute", changed):
            await self.start()
            await self.vote("yes")
            await asyncio.wait_for(self.run.task, 5)
        self.assertEqual(states, ["FAILED"])
        self.execute.assert_awaited_once()
        self.launch.assert_not_called()
        self.assertEqual(list(self.work.iterdir()), [])

    async def test_approve_at_299(self):
        await self.start()
        self.now += 299
        await self.vote("yes")
        await asyncio.wait_for(self.run.task, 5)
        self.assert_once()

    async def expired(self, offset, remaining):
        await self.start(offset)
        self.assertEqual(self.job().approval_deadline, self.now + remaining)
        self.now += remaining
        await self.vote("late")
        await self.vote("again")
        self.assertEqual(self.job().state, "EXPIRED")
        self.assert_idle()
        # Advancing Ledger time does not advance asyncio's real wait_for timer.
        await asyncio.wait_for(self.router.close(), 3)
        self.assert_idle()

    async def test_expired_at_300(self):
        await self.expired(0, 300)

    async def test_expired_at_job_deadline(self):
        await self.expired(780, 120)
