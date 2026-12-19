"""AT-09: interrupt a real container run before the host receives its exit record."""

import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ghostco.config import Settings
from ghostco.host import Host, _docker
from ghostco.ledger import Busy, Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import Proposal
from ghostco.router import Router

SCOPE = Scope("lab", "owner", "dm", "root")
POST = Post("root", "dm", "root", "追記して")
CRASH = 73


def settings(folder):
    return Settings(folder / "home", folder / "work", "lab", "owner", "")


class Fixture:
    def __init__(self):
        self.ticket = asyncio.Future()
        self.sent = []
        self.planned = 0

    async def propose(self, instructions, messages, **options):
        self.planned += 1
        return Proposal("追記", "with open('counter', 'a') as f: f.write('x')")

    async def send(self, channel, root, text, *, approval=False):
        self.sent.append(text)
        if approval:
            self.ticket.set_result(re.search(r"!approve ([0-9a-f]{8})", text)[1])


class CrashHost(Host):
    async def _launch(self, req, deadline, stop, cli=None, cid=""):
        (self.home / "owned-container").write_text(cid, encoding="ascii")
        result = await super()._launch(req, deadline, stop, cli, cid)
        if result.state == "DONE":
            # Abrupt exit skips the parent host's receipt commit and container removal.
            os._exit(CRASH)
        raise RuntimeError("The isolated probe could not finish")


async def interrupt(folder):
    cfg = settings(folder)
    agent = Fixture()
    router = Router(cfg, Ledger(cfg.ledger), CrashHost(cfg.home / "host"), agent, agent)
    await router.handle(POST)
    task = router.active.task
    ticket = await asyncio.wait_for(agent.ticket, 5)
    await router.handle(Post("approve", "dm", "root", "!approve " + ticket))
    await asyncio.wait_for(task, 32)
    raise RuntimeError("Missing interruption")


@unittest.skipUnless(os.getenv("GHOSTCO_TEST_DOCKER") == "1", "requires disposable Docker")
class ContainerCrash(unittest.IsolatedAsyncioTestCase):
    async def test_status_reconciles_after_an_interrupted_host(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            cfg = settings(folder)
            cfg.workspace.mkdir()
            cfg.workspace.chmod(0o777)
            marker = cfg.home / "host" / "owned-container"
            try:
                child = await asyncio.to_thread(
                    subprocess.run,
                    [sys.executable, "-B", str(Path(__file__).resolve()), "--interrupt", temp],
                    cwd=temp,
                    env={
                        **os.environ,
                        "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
                    },
                    timeout=45,
                    capture_output=True,
                )
                self.assertEqual(child.returncode, CRASH)
                db = Ledger(cfg.ledger)
                db.recover()
                job = db.latest(SCOPE)
                self.assertEqual(job.state, "UNKNOWN")
                self.assertEqual((cfg.workspace / "counter").read_bytes(), b"x")
                with self.assertRaises(Busy):
                    db.receive(SCOPE, "blocked", str(cfg.workspace))
                host = Host(cfg.home / "host")
                try:
                    self.assertEqual(host.lookup(job.run_id).state, "UNKNOWN")
                    chat = Fixture()
                    router = Router(cfg, db, host, chat, chat)
                    await router.handle(POST)
                    await router.handle(Post("cross", "dm", "other", "!status"))
                    self.assertEqual(db.latest(SCOPE).state, "UNKNOWN")
                    for pid in ("check", "recheck"):
                        await router.handle(Post(pid, "dm", "root", "!status"))
                        self.assertIn("CANCELLED", chat.sent[-1])
                        self.assertIn("プログラム DONE", chat.sent[-1])
                        self.assertIn("変更は未確認", chat.sent[-1])
                    self.assertEqual(db.latest(SCOPE).state, "CANCELLED")
                    self.assertEqual(host.lookup(job.run_id).state, "DONE")
                    self.assertEqual(chat.planned, 0)
                    self.assertFalse(chat.ticket.done())
                    self.assertEqual((cfg.workspace / "counter").read_bytes(), b"x")
                    self.assertIsNotNone(db.receive(SCOPE, "new", str(cfg.workspace)))
                finally:
                    host.close()
            finally:
                if marker.is_file():
                    cid = marker.read_text(encoding="ascii")
                    self.assertRegex(cid, r"^[0-9a-f]{64}$")
                    with tempfile.TemporaryDirectory(dir=folder) as config:
                        await _docker([shutil.which("docker"), "--config", config], "rm", "-f", cid)


if __name__ == "__main__":
    if (
        len(sys.argv) == 3
        and sys.argv[1] == "--interrupt"
        and os.getenv("GHOSTCO_TEST_DOCKER") == "1"
    ):
        asyncio.run(interrupt(Path(sys.argv[2])))
    else:
        unittest.main()
