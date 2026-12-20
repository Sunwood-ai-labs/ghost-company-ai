import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from ghostco.browser.engine import URLS, Engine
from ghostco.browser.management import Panel


class PanelLanguages(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.engine = Engine(Path(home.name))
        self.panel = Panel(self.engine, 1)
        server = await asyncio.start_server(self.panel.handle, "127.0.0.1", 0)
        await self.enterAsyncContext(server)
        self.panel.host = f"127.0.0.1:{server.sockets[0].getsockname()[1]}"
        self.origin = f"http://{self.panel.host}"
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(
                base_url=self.origin,
                trust_env=False,
                timeout=2,
                auth=("admin", self.panel.password),
                headers={"Accept-Language": "en-US,en;q=0.9"},
            )
        )

    async def test_language_links_only_read(self):
        self.assertIn('<html lang="ja"', self.panel.form())
        before = [self.engine.policy(key) for key in URLS]
        for path, lang, other in [
            ("/", "en", "ja"),
            ("/?lang=ja", "ja", "en"),
            ("/?lang=en", "en", "ja"),
        ]:
            page = await self.client.get(path)
            self.assertEqual(page.status_code, 200)
            self.assertIn(f'<html lang="{lang}"', page.text)
            self.assertIn(f'href="/?lang={other}"', page.text)
            self.assertIn(f'action="/?lang={lang}"', page.text)
            self.assertIn(
                f"style-src 'nonce-{self.panel.nonce}'", page.headers["content-security-policy"]
            )
            self.assertIn("form-action 'self'", page.headers["content-security-policy"])
        self.assertEqual(before, [self.engine.policy(key) for key in URLS])

    async def test_negotiation_and_guide(self):
        for header, lang in [("ja-JP,en;q=0.9", "ja"), ("ja;q=0.3,EN-gb", "en"), ("en;q=0", "ja")]:
            page = await self.client.get("/", headers={"Accept-Language": header})
            self.assertIn(f'<html lang="{lang}"', page.text)
        with patch.object(self.engine, "isolated", return_value=False):
            page = (await self.client.get("/")).text
            for phrase in (
                "6,000",
                "Linux",
                "Signing in",
                "already sent",
                "resume sharing",
                "!check",
                "new DM",
            ):
                self.assertIn(phrase, page)
            self.assertEqual(page.count('name="share"'), 1)
        with patch.object(self.engine, "isolated", return_value=True):
            page = (await self.client.get("/")).text
            self.assertEqual(page.count("Sign in manually"), 2)
            self.assertNotIn("Linux", page)

    async def test_save_and_revoke_redirect(self):
        for lang in ("ja", "en"):
            path = f"/?lang={lang}"
            for op, enabled in [("save", True), ("revoke", False)]:
                result = await self.client.post(
                    path,
                    headers={"Origin": self.origin},
                    data={"key": "public", "op": op, "share": "on"},
                    follow_redirects=True,
                )
                self.assertEqual(result.history[0].status_code, 303)
                self.assertEqual(result.history[0].headers["location"], path)
                self.assertIn(f'<html lang="{lang}"', result.text)
                self.assertEqual(self.engine.policy("public").share, enabled)
                self.assertEqual('value="revoke"' in result.text, enabled)

    async def test_rejections_do_not_grant(self):
        path = "/?lang=en"
        self.assertEqual((await self.client.get(path, auth=None)).status_code, 401)
        self.assertEqual(
            (await self.client.get(path, headers={"Host": "invalid"})).status_code, 403
        )
        data = {"key": "public", "op": "save", "share": "on"}
        for target, origin in [
            (path, "https://example.invalid"),
            ("/?lang=en&lang=ja", self.origin),
            ("/?lang=de", self.origin),
        ]:
            response = await self.client.post(target, headers={"Origin": origin}, data=data)
            self.assertEqual(response.status_code, 403)
        for lang, error in [("en", "Request denied"), ("ja", "操作を拒否しました")]:
            response = await self.client.post(
                f"/?lang={lang}",
                headers={"Origin": self.origin},
                data={**data, "account": "invalid"},
            )
            self.assertEqual(response.status_code, 403)
            self.assertIn(error, response.text)
            self.assertIn(f'href="/?lang={lang}"', response.text)
        self.assertFalse(self.engine.policy("public").share)
