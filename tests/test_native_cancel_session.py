import asyncio
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ghostco import native, native_relay
from ghostco.config import Settings
from ghostco.host import Host
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import ModelConfig, Proposal
from ghostco.router import Router


@unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
class NativeCancelSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_reaps_session_and_discards_late_answer(self):
        root = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="ghost-stop-"))).resolve()
        dm = "d" * 26
        first = Scope("site", "owner", dm, "first")
        other = Scope("site", "owner", dm, "other")
        padding = max(1, 185 - len(str(native_relay.location(base, first, "single"))) - 1)
        home = base / "会 話".ljust(padding, "x")
        (home / "native").mkdir(mode=0o700, parents=True)
        shutil.copytree(root, home / "native" / "runtime")
        folder = native_relay.location(home, first, "single")
        self.assertGreaterEqual(len(str(folder)), 185)
        work = base / "work"
        work.mkdir()
        settings = Settings(home, work, "site", "owner", "")
        ledger = Ledger(settings.ledger)
        host = Host(home / "host", unsafe_local=True)
        self.addCleanup(host.close)
        transport = AsyncMock()
        transport.bot_name = "labrobot"
        model = AsyncMock(spec=["config", "propose"])
        model.config = ModelConfig("http://localhost:1234/v1", "local")
        entered = asyncio.Event()
        cancelled = asyncio.Event()
        late = asyncio.get_running_loop().create_future()

        async def propose(*args, **kwargs):
            if entered.is_set():
                return Proposal("別会話の回答")
            entered.set()
            try:
                # The underlying result can still arrive after the adapter is cancelled.
                return await asyncio.shield(late)
            except asyncio.CancelledError:
                cancelled.set()
                raise

        model.propose = AsyncMock(side_effect=propose)
        router = Router(settings, ledger, host, model, transport)
        children = []
        spawn = asyncio.create_subprocess_exec

        async def observe(*args, **kwargs):
            child = await spawn(*args, **kwargs)
            children.append(child)
            return child

        async def cleanup():
            for child in children:
                if child.returncode is None:
                    child.kill()
                    await asyncio.wait_for(child.wait(), 5)

        self.addAsyncCleanup(cleanup)
        self.addAsyncCleanup(router.close)
        with patch("ghostco.native_relay.asyncio.create_subprocess_exec", observe):
            async with asyncio.timeout(45):
                await router.handle(Post(first.root, dm, first.root, "!ghost single 最初の質問"))
                await asyncio.wait_for(entered.wait(), 20)
                job = ledger.latest(first)
                task = router.native.lines[first].task
                self.assertEqual(len(children), 1)
                self.assertIsNone(children[0].returncode)
                self.assertTrue(folder.is_dir())

                await router.handle(Post("stop", dm, first.root, "!stop"))
                self.assertTrue(cancelled.is_set())
                self.assertTrue(task.done())
                self.assertNotIn(first, router.native.lines)
                self.assertIsNotNone(children[0].returncode)
                self.assertEqual(ledger.get(job.job_id).state, "CANCELLED")

                late.set_result(Proposal("停止後の遅延回答"))
                await router.handle(Post(other.root, dm, other.root, "!ghost single 次の質問"))
                await router.native.lines[other].task
                self.assertEqual(len(children), 2)
                self.assertEqual(children[1].returncode, 0)
                self.assertEqual(ledger.latest(other).state, "DONE")
                self.assertEqual(ledger.get(job.job_id).state, "CANCELLED")
                self.assertEqual(model.propose.await_count, 2)
                deliveries = transport.send.await_args_list
                self.assertNotIn("停止後の遅延回答", str(deliveries))
                self.assertEqual(
                    [c.args[:2] for c in deliveries if "別会話の回答" in c.args[2]],
                    [(dm, other.root)],
                )
