"""AT-08 and AT-10 through the DM boundary with a disposable local Host."""

import asyncio
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ghostco import host
from ghostco.config import Settings
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import Proposal
from ghostco.router import Router


class DM:
    def __init__(self):
        self.sent = []
        self.ticket = asyncio.Queue()
        self.failed = []

    async def send(self, channel, root, text, *, approval=False):
        if text.startswith("DONE　J-"):
            self.failed.append((channel, root, text))
            raise OSError("result delivery failed")
        self.sent.append((channel, root, text))
        if approval:
            self.ticket.put_nowait(re.search(r"!approve ([a-f0-9]{8})", text)[1])


class ChangeVisibility(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.work = root / "work"
        self.work.mkdir()
        self.settings = Settings(root / "home", self.work, "site", "owner", "")
        self.scope = Scope("site", "owner", "dm", "root")
        self.open_runtime()
        self.addAsyncCleanup(self.close_runtime)

    def open_runtime(self):
        self.dm = DM()
        self.model = AsyncMock()
        self.ledger = Ledger(self.settings.ledger)
        self.ledger.recover()
        self.host = host.Host(self.settings.home / "host", unsafe_local=True)
        self.router = Router(self.settings, self.ledger, self.host, self.model, self.dm)

    async def close_runtime(self):
        await self.router.close()
        self.host.close()

    async def send(self, pid, text, root="root"):
        await asyncio.wait_for(self.router.handle(Post(pid, "dm", root, text)), 6)

    async def approve(self, code):
        self.model.propose.side_effect = [Proposal("実行", code), Proposal("報告")]
        await self.send("root", "依頼")
        task = self.router.active.task
        ticket = await asyncio.wait_for(self.dm.ticket.get(), 3)
        self.assertEqual(list(self.work.iterdir()), [])
        await self.send("vote", "!approve " + ticket)
        return task

    async def reply(self, pid, command, root="root"):
        start = len(self.dm.sent)
        await self.send(pid, command, root)
        messages = self.dm.sent[start:]
        self.assertTrue(messages)
        for channel, thread, _ in messages:
            self.assertEqual((channel, thread), ("dm", root))
        return messages[-1][2]

    async def check_private(self):
        self.assertTrue(all(row[:2] == ("dm", "root") for row in self.dm.sent))
        start = len(self.dm.sent)
        await self.reply("other-status", "!status", "other")
        self.assertEqual(
            self.dm.sent[start:], [("dm", "other", "このスレッドに依頼はありません。")]
        )

    async def stop_after(self, code):
        ready = asyncio.Event()
        chunks = host._chunks

        # Observe real stdout after all files close, without polling or a socket.
        async def observe(stream):
            async for chunk in chunks(stream):
                if b"!" in chunk:
                    ready.set()
                yield chunk

        with patch.object(host, "_chunks", observe):
            task = await self.approve(code + "\nimport time\nprint('!', flush=True)\ntime.sleep(8)")
            await asyncio.wait_for(ready.wait(), 4)
            stopped = await self.reply("stop", "!stop")
            self.assertTrue(task.done())
        status = await self.reply("status", "!status")
        job = self.ledger.latest(self.scope)
        self.assertEqual(job.state, "CANCELLED")
        for text in (stopped, status):
            self.assertIn(f"J-{job.job_id} CANCELLED", text)
            self.assertIn("直近のプログラム CANCELLED", text)
        await self.check_private()
        return stopped, status

    async def test_stop_after_21_writes(self):
        replies = await self.stop_after(
            "from pathlib import Path\nfor i in range(21): Path(f'item{i:02}').write_text('ok')"
        )
        names = [f"item{i:02}" for i in range(21)]
        self.assertEqual(sorted(p.name for p in self.work.iterdir()), names)
        for text in replies:
            self.assertIn("変更21件", text)
            self.assertEqual(
                re.findall(r"(?m)^(?:追加|変更|削除) .+$", text),
                [f"追加 {name}" for name in names[:20]],
            )
            self.assertEqual(re.findall(r"残り\d+件", text), ["残り1件"])
            self.assertNotIn(names[-1], text)

    async def test_stop_without_changes(self):
        for text in await self.stop_after("pass"):
            self.assertIn("変更0件", text)
            self.assertNotIn("変更は未確認", text)
        self.assertEqual(list(self.work.iterdir()), [])

    async def test_stop_with_failed_snapshot(self):
        with patch.object(host, "_snapshot", return_value=None):
            replies = await self.stop_after(
                "from pathlib import Path\nPath('private').write_text('ok')"
            )
        self.assertEqual((self.work / "private").read_text(), "ok")
        for text in replies:
            self.assertIn("変更は未確認", text)
            self.assertNotIn("変更0件", text)

    async def test_failed_result_after_restart(self):
        task = await self.approve("with open('effect', 'a') as f: f.write('once')")
        await asyncio.wait_for(task, 6)
        job = self.ledger.latest(self.scope)
        self.assertEqual(len(self.dm.failed), 1)
        channel, root, result = self.dm.failed[0]
        self.assertEqual((channel, root), ("dm", "root"))
        self.assertIn(f"DONE　J-{job.job_id}", result)
        self.assertIn("追加 effect", result)
        path = self.work / "effect"
        self.assertEqual(path.read_text(), "once")
        await self.close_runtime()
        self.open_runtime()
        status = await self.reply("status", "!status")
        self.assertIn(f"J-{job.job_id} DONE", status)
        self.assertIn("配送 result 失敗", status)
        self.assertIn("追加 effect", status)
        await self.check_private()
        await self.send("root", "依頼")
        self.assertIsNone(self.router.active)
        self.model.propose.assert_not_called()
        self.assertEqual(self.ledger.latest(self.scope).job_id, job.job_id)
        self.assertEqual(path.read_text(), "once")
