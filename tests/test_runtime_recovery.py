"""CORE approval, Docker lifecycle and durable replay checks on an isolated Linux runner."""

import asyncio
import json
import os
import re
import shutil
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

from ghostco.config import Settings
from ghostco.host import Host, _docker
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import Proposal
from ghostco.router import Router

POST = Post("root", "dm", "root", "追記して")
SCOPE = Scope("site", "owner", "dm", "root")
APPEND = """import os
assert os.getuid() == 65534
with open("counter", "ab") as f:
    f.write(b"x")
"""
HOLD = """import time
with open("ready", "wb") as f:
    f.write(b"!")
time.sleep(60)
"""


class Chat:
    def __init__(self, code):
        self.code = code
        self.calls = []
        self.messages = []
        self.ticket = asyncio.Queue()

    async def propose(self, instructions, messages, *, after_success=False):
        self.calls.append(after_success)
        return Proposal("追記済み") if after_success else Proposal("追記", self.code)

    async def send(self, channel, root, text, *, approval=False):
        self.messages.append(text)
        if approval:
            self.ticket.put_nowait(re.search(r"!approve ([0-9a-f]{8})", text)[1])


@asynccontextmanager
async def listener(settings, chat):
    ledger = Ledger(settings.ledger)
    ledger.recover()
    host = Host(settings.home / "host")
    try:
        router = Router(settings, ledger, host, chat, chat)
        try:
            yield router
        finally:
            await asyncio.wait_for(router.close(), 20)
    finally:
        host.close()


@unittest.skipUnless(os.getenv("GHOSTCO_TEST_DOCKER") == "1", "requires local Linux Docker")
class RuntimeRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def docker(self, *args):
        return await _docker(self.cli, *args, timeout=6)

    async def container(self):
        cid = await self.docker("ps", "-aq", "--no-trunc", "--filter", f"name=^/{self.name}$")
        if not cid:
            return None
        self.assertRegex(cid, r"^[0-9a-f]{64}$")
        info = json.loads(await self.docker("container", "inspect", cid))[0]
        self.assertEqual(info["Name"], "/" + self.name)
        self.assertEqual(info["Id"], cid)
        mounts = [m["Source"] for m in info["Mounts"] if m["Destination"] == "/work"]
        self.assertEqual(mounts, [str(self.work)])
        return info

    async def cleanup_container(self):
        info = await self.container()
        if info:
            await self.docker("rm", "-f", info["Id"])
            self.assertIsNone(await self.container())

    async def exercise(self, stop):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.work = base / "work"
        self.work.mkdir()
        self.work.chmod(0o777)
        config = base / "docker"
        config.mkdir()
        docker = shutil.which("docker")
        self.assertIsNotNone(docker)
        self.cli = [docker, "--config", str(config)]
        settings = Settings(base / "home", self.work, "site", "owner", "")
        chat = Chat(APPEND + (HOLD if stop else ""))
        expected = "CANCELLED" if stop else "DONE"
        if stop:
            # Signal after closing counter. No timing assumption about image startup.
            fifo = self.work / "ready"
            os.mkfifo(fifo)
            fifo.chmod(0o666)
            fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
            self.addCleanup(os.close, fd)
            ready = asyncio.Event()
            loop = asyncio.get_running_loop()
            loop.add_reader(fd, ready.set)
            self.addCleanup(loop.remove_reader, fd)

        async with asyncio.timeout(60), listener(settings, chat) as router:
            await router.handle(POST)
            run = router.active
            token = await asyncio.wait_for(chat.ticket.get(), 5)
            req = run.pending.request
            self.assertEqual(req.workspace, self.work)
            self.assertRegex(req.run_id, r"^[0-9a-f]{32}$")
            self.name = "ghostco-" + req.run_id
            self.assertIsNone(await self.container())
            self.addAsyncCleanup(self.cleanup_container)
            command = "!approve " + token
            vote = Post("vote", "dm", "root", command)
            await asyncio.gather(
                router.handle(vote),
                router.handle(Post("racing-vote", "dm", "root", command)),
            )
            self.assertEqual(sum("有効な確認番号がありません" in m for m in chat.messages), 1)
            if stop:
                await asyncio.wait_for(ready.wait(), 40)
                loop.remove_reader(fd)
                self.assertEqual(os.read(fd, 1), b"!")
                self.assertTrue((await self.container())["State"]["Running"])
                self.assertEqual(router.ledger.latest(SCOPE).state, "RUNNING")
                self.assertEqual((self.work / "counter").read_bytes(), b"x")
                await router.handle(Post("stop", "dm", "root", "!stop"))
            else:
                await asyncio.shield(run.task)
            self.assertIsNone(router.active)
            self.assertEqual(router.host.lookup(req.run_id).state, expected)
            self.assertEqual(router.ledger.latest(SCOPE).state, expected)
            self.assertEqual(chat.calls, [False] if stop else [False, True])
            self.assertIsNone(await self.container())

        fresh = Chat(chat.code)
        async with asyncio.timeout(15), listener(settings, fresh) as restarted:
            await restarted.handle(POST)
            await restarted.handle(vote)
            self.assertEqual(fresh.messages, [])
            await restarted.handle(Post("replay", "dm", "root", command))
            self.assertIn("有効な確認番号がありません", fresh.messages[-1])
            self.assertFalse(
                restarted.ledger.decide(
                    SCOPE,
                    run.job_id,
                    token,
                    True,
                    req.run_id,
                    req.request_id,
                    req.code,
                    req.context,
                )
            )
            await restarted.handle(Post("status", "dm", "root", "!status"))
            self.assertIn(f"J-{run.job_id} {expected}", fresh.messages[-1])
            self.assertEqual(restarted.ledger.latest(SCOPE).state, expected)
            self.assertEqual(restarted.host.lookup(req.run_id).state, expected)
            self.assertIsNone(restarted.active)
            self.assertEqual(fresh.calls, [])
            self.assertTrue(fresh.ticket.empty())
        self.assertEqual((self.work / "counter").read_bytes(), b"x")
        self.assertIsNone(await self.container())

    async def test_approved_append_racing_votes_and_restart(self):
        await self.exercise(False)

    async def test_stop_running_append_and_restart(self):
        await self.exercise(True)
