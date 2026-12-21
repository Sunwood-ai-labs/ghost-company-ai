"""AT-14 without a broker UID. Only the page, model and chat transport are doubles."""

import asyncio
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from ghostco.browser import Browser, BrowserError, Selection
from ghostco.browser.engine import URLS
from ghostco.browser.management import Panel
from ghostco.config import Settings
from ghostco.host import Host
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import Proposal
from ghostco.router import Router


class UnisolatedFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_denied_profiles_leave_public_and_normal_dm_usable(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        work = base / "workspace"
        work.mkdir()
        cfg = Settings(base / "home", work, "lab", "owner", "")
        ledger = Ledger(cfg.ledger)
        host = Host(cfg.home / "host", unsafe_local=True)
        self.addCleanup(host.close)
        browser = Browser(cfg.home)
        browser._uid = ""
        engine = browser._local
        self.assertFalse(engine.isolated())
        panel = Panel(engine, 8765)
        self.assertEqual(panel.form().count("共有不可"), 2)
        model = AsyncMock()
        model.read.return_value = "PUBLIC-ANSWER"
        model.propose.return_value = Proposal("NORMAL-ANSWER")
        chat = AsyncMock()
        router = Router(cfg, ledger, host, model, chat, browser=browser)
        self.addAsyncCleanup(router.close)
        bodies = {"work": "WORK-INBOX", "personal": "PERSONAL-INBOX", "public": "PUBLIC-PAGE"}
        visits = []

        @asynccontextmanager
        async def context(key):
            visits.append(key)
            page = Mock(url=URLS[key])
            page.goto = AsyncMock(return_value=Mock(ok=True, request=Mock(redirected_from=None)))
            page.locator.return_value.inner_text = AsyncMock(return_value=bodies[key])
            page.locator.return_value.locator.return_value.all_inner_texts = AsyncMock(
                return_value=["Public manual"]
            )
            page.locator.return_value.count = AsyncMock(return_value=0)
            yield SimpleNamespace(pages=[page])

        async def complete(pid, root, text, expected):
            offset = chat.send.await_count
            await router.handle(Post(pid, "dm", root, text))
            self.assertIsNotNone(router.active)
            await asyncio.wait_for(router.active.task, 4)
            job = ledger.latest(Scope("lab", "owner", "dm", root))
            self.assertEqual(job.state, "DONE")
            replies = [c.args[2] for c in chat.send.await_args_list[offset:] if c.args[1] == root]
            self.assertIn("受付", replies[0])
            self.assertIn("DONE", replies[-1])
            self.assertIn(expected, replies[-1])

        private = []
        with patch.object(engine, "context", context):
            for key in ("work", "personal"):
                account = f"linked-{key}-user"
                with self.assertRaises(BrowserError):
                    await panel.apply(f"key={key}&op=save&account={account}&share=on")
                self.assertFalse(engine.policy(key).share)
                # Seed an earlier grant only. All reads use the real unisolated check.
                with patch.object(engine, "isolated", return_value=True):
                    engine.save(key, account, True)
                policy = engine.policy(key)
                private.extend([account, policy.revision, bodies[key]])
                with self.assertRaises(BrowserError):
                    await engine.inspect(Selection(key, policy.revision), True)
                await router.handle(Post(key, "dm", key, f"!profile {key}"))
                self.assertIn("権限分離", chat.send.await_args.args[2])
                self.assertIsNone(ledger.latest(Scope("lab", "owner", "dm", key)))
            self.assertEqual(visits, [])
            await panel.apply("key=public&op=save&share=on")
            await router.handle(Post("pub", "dm", "pub", "!profile public"))
            await complete("read", "pub", "!ask summarize", "PUBLIC-ANSWER")
            self.assertIn("**Heading**　Public manual", chat.send.await_args.args[2])
            await complete("normal", "normal", "ordinary request", "NORMAL-ANSWER")
        self.assertEqual(visits, ["public"])
        model.read.assert_awaited_once_with("summarize", "PUBLIC-PAGE")
        model.propose.assert_awaited_once()
        ordinary = repr(model.propose.await_args)
        self.assertIn("ordinary request", ordinary)
        for marker in ("PUBLIC-PAGE", "PUBLIC-ANSWER", "summarize"):
            self.assertNotIn(marker, ordinary)
        for marker in private:
            self.assertNotIn(marker, repr((model.mock_calls, chat.mock_calls)))


if __name__ == "__main__":
    unittest.main()
