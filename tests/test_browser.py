import asyncio
import base64
import os
import tempfile
import unittest
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from ghostco.browser import Browser, BrowserError, Selection, broker
from ghostco.browser.engine import URLS, Engine
from ghostco.browser.management import Panel


class BrowserTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.engine = Engine(self.home)
        self.browser = Browser(self.home)
        self.answer = AsyncMock(return_value="ok")

    async def test_only_registered_sources_supply_private_launch_options(self):
        """Profile launchers own their fixture proxy, DNS rules and certificate pin."""
        launch = AsyncMock(return_value=SimpleNamespace(close=AsyncMock()))

        @asynccontextmanager
        async def driver():
            yield SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=launch))

        self.engine.root.mkdir(mode=0o700)
        api = SimpleNamespace(async_playwright=driver)
        with (
            patch.dict("sys.modules", {"playwright.async_api": api}),
            patch.object(self.engine, "isolated", return_value=True),
        ):
            for key in ("public", "work", "personal"):
                async with self.engine.context(key):
                    pass
                options = launch.await_args.kwargs
                self.assertNotIn("args", options)
                self.assertTrue(options.get("java_script_enabled", True))
                self.assertFalse(options["accept_downloads"])
                self.assertEqual(options["service_workers"], "block")
            async with self.engine.context("public", registered=True):
                pass
            options = launch.await_args.kwargs
            self.assertFalse(options["java_script_enabled"])
            self.assertIn("--host-resolver-rules=MAP * ~NOTFOUND", options["args"])
            self.assertIn("--no-proxy-server", options["args"])
            self.assertFalse(options["accept_downloads"])
            self.assertEqual(options["service_workers"], "block")

    async def test_login_keeps_context_alive_after_the_login_tab_closes(self):
        events = []
        guard = SimpleNamespace(set_content=AsyncMock(), is_closed=lambda: False)

        async def closed(*args, **kwargs):
            events.append("close login")

        login = SimpleNamespace(
            goto=AsyncMock(), wait_for_event=closed, is_closed=lambda: bool(events)
        )
        ctx = SimpleNamespace(pages=[guard], new_page=AsyncMock(return_value=login))

        @asynccontextmanager
        async def context(key, login):
            self.assertEqual((key, login), ("work", True))
            yield ctx
            events.append("close context")

        async def settle(delay):
            self.assertGreaterEqual(delay, 5)
            events.append("settle")

        with (
            patch.object(self.engine, "context", context),
            patch("ghostco.browser.engine.asyncio.sleep", settle),
        ):
            await self.engine.login("work")
        self.assertEqual(events, ["close login", "settle", "close context"])
        login.goto.assert_awaited_once_with(URLS["work"], wait_until="domcontentloaded")
        guard.set_content.assert_awaited_once()

    async def test_unisolated_even_with_prior_grant(self):
        panel = Panel(self.engine, 8765)
        with patch.object(self.engine, "isolated", return_value=True):
            self.engine.save("work", "alice", True)
        selection = Selection("work", self.engine.policy("work").revision)
        with self.assertRaises(BrowserError):
            await panel.apply("key=work&op=save&account=alice&share=on")
        with self.assertRaises(BrowserError):
            await self.engine.inspect(selection, True)
        with self.assertRaises(BrowserError):
            await broker.dispatch(self.engine, ["read", "work", selection.revision])
        self.browser._uid = ""
        with self.assertRaises(BrowserError):
            await self.browser.ask(selection, "?", self.answer)
        self.answer.assert_not_awaited()
        self.assertIn("権限分離", panel.form())
        await panel.apply("key=work&op=revoke")
        self.assertFalse(self.engine.policy("work").share)

    async def test_panel_describes_capability_without_claiming_saved_credentials(self):
        panel = Panel(self.engine, 8765)
        with patch.object(self.engine, "isolated", return_value=False):
            page = panel.form()
            self.assertNotIn("保存あり", page)
            self.assertEqual(page.count("OSの権限分離"), 1)
            self.assertEqual(page.count("共有不可"), 2)
            self.assertIn("!profile public", page)
            self.assertEqual(page.count('name="share"'), 1)
            await panel.apply("key=public&op=save&share=on")
            granted = panel.form()
            self.assertIn("共有中", granted)
            self.assertIn("共有を撤回", granted)
            self.assertNotIn("共有中", page)
            await panel.apply("key=public&op=revoke")
            self.assertNotIn("共有中", panel.form())
        with patch.object(self.engine, "isolated", return_value=True):
            form = panel.form()
            self.assertEqual(form.count("手動ログイン</button>"), 2)
            self.assertNotIn("共有不可", form)
            self.assertNotIn("OSの権限分離", form)

    async def test_panel_guides_setup_and_resharing(self):
        panel = Panel(self.engine, 8765)
        guide = "https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/docs/browser.md"
        for isolated in (False, True):
            with patch.object(self.engine, "isolated", return_value=isolated):
                page = panel.form()
            if isolated:
                self.assertNotIn(guide, page)
            else:
                self.assertIn("管理者", page)
                self.assertIn("Linux", page)
                self.assertIn("別々のユーザー", page)
                self.assertEqual(page.count(guide), 1)
                self.assertIn(f'<a href="{guide}" target="_blank" rel="noopener noreferrer">', page)
            self.assertIn("送信済みの本文は取り消せません", page)
            self.assertIn("新規 DM", page)
            for key in ("public", "work", "personal"):
                self.assertIn(f"<code>!profile {key}</code>", page)
            self.assertIn("同じスレッドで <code>!check</code>", page)
            self.assertIn("登録URL", page)
            self.assertIn("ログイン中のGitHub ID", page)

    async def test_pattern_is_local_authenticated_and_optional(self):
        from importlib.resources import files

        import httpx

        for plain in (False, True):
            panel = Panel(self.engine, 1, plain=plain)
            server = await asyncio.start_server(panel.handle, "127.0.0.1", 0)
            panel.host = f"127.0.0.1:{server.sockets[0].getsockname()[1]}"
            async with (
                server,
                httpx.AsyncClient(
                    base_url=f"http://{panel.host}", trust_env=False, timeout=3
                ) as client,
            ):
                url = "/ghost-office.png"
                self.assertEqual((await client.get(url)).status_code, 401)
                client.auth = ("admin", panel.password)
                html = await client.get("/")
                self.assertEqual(html.status_code, 200)
                self.assertEqual(html.headers.get("x-dns-prefetch-control"), "off")
                self.assertIn("img-src 'self'", html.headers["content-security-policy"])
                self.assertEqual('lang="ja" data-plain' in html.text, plain)
                image = await client.get(url)
                if plain:
                    self.assertEqual(image.status_code, 403)
                else:
                    self.assertEqual(image.headers["content-type"], "image/png")
                    self.assertEqual(
                        image.content,
                        files("ghostco.browser").joinpath("ghost-office.png").read_bytes(),
                    )
                self.assertEqual((await client.post(url)).status_code, 403)
                self.assertEqual((await client.get("/else.png")).status_code, 403)

    async def test_panel_auth_and_origin(self):
        panel = Panel(self.engine, 1)
        server = await asyncio.start_server(panel.handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        panel.host = f"127.0.0.1:{port}"
        auth = base64.b64encode(f"admin:{panel.password}".encode()).decode()

        async def post(token, origin):
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            body = "key=public&op=save&share=on"
            writer.write(
                (
                    f"POST / HTTP/1.1\r\nHost: {panel.host}\r\nAuthorization: Basic {token}\r\n"
                    f"Origin: {origin}\r\nContent-Length: {len(body)}\r\n"
                    f"Content-Type: application/x-www-form-urlencoded\r\n\r\n{body}"
                ).encode()
            )
            response = await asyncio.wait_for(reader.read(), 2)
            writer.close()
            return response.split()[1]

        async with server:
            self.assertEqual(await post("invalid", "http://" + panel.host), b"401")
            self.assertEqual(await post(auth, "https://example.invalid"), b"403")
            self.assertFalse(self.engine.policy("public").share)
            self.assertEqual(await post(auth, "http://" + panel.host), b"303")
            self.assertTrue(self.engine.policy("public").share)

    async def test_reject_arbitrary_targets_and_operations(self):
        for name in ("../work", "https://example.com/", "default"):
            with self.assertRaises(BrowserError):
                self.browser.select(name)
        with patch.object(self.engine, "isolated", return_value=True):
            for message in (
                ["click", "work", ""],
                ["select", "work", "", "url"],
                ["select", "unknown", ""],
                ["read", "public", ""],
            ):
                with self.assertRaises(BrowserError):
                    await broker.dispatch(self.engine, message)

    async def test_account_redirect_and_revocation(self):
        # Exercise the entire broker policy with an in-memory transport and fake DOM.
        engine = self.engine
        page = SimpleNamespace(url=URLS["work"])
        page.goto = AsyncMock(
            return_value=SimpleNamespace(ok=True, request=SimpleNamespace(redirected_from=None))
        )
        marker = SimpleNamespace(count=AsyncMock(), get_attribute=AsyncMock())
        body = SimpleNamespace(inner_text=AsyncMock())
        page.locator = lambda selector: body if selector == "body" else marker

        @asynccontextmanager
        async def context(key):
            yield SimpleNamespace(pages=[page])

        async def transport(selection, op):
            return await broker.dispatch(engine, [op, selection.profile_id, selection.revision])

        with (
            patch.object(engine, "isolated", return_value=True),
            patch.object(engine, "context", context),
            patch.object(self.browser, "_run", transport),
        ):
            engine.save("work", "alice", True)
            selection = Selection("work", engine.policy("work").revision)
            for count, name, suffix in [
                (0, "", ""),
                (2, "alice", ""),
                (1, "bob", ""),
                (1, "", ""),
                (1, "alice", "?x"),
                (1, "alice", "#x"),
                (1, "alice", "/other"),
            ]:
                page.url = URLS["work"] + suffix
                marker.count.return_value = count
                marker.get_attribute.return_value = name
                with self.assertRaises(BrowserError):
                    await self.browser.ask(selection, "?", self.answer)
            body.inner_text.assert_not_awaited()
            page.url = URLS["work"]
            await self.browser.check(selection)
            body.inner_text.assert_not_awaited()

            for change in ("account", "url", "revoke"):

                def mutate(change=change):
                    if change == "account":
                        marker.get_attribute.return_value = "bob"
                    elif change == "url":
                        page.url += "#changed"
                    else:
                        engine.save("work", "alice", False)
                        engine.save("work", "alice", True)
                    return "private"

                page.url = URLS["work"]
                marker.get_attribute.return_value = "alice"
                body.inner_text.side_effect = mutate
                with self.assertRaises(BrowserError):
                    await self.browser.ask(selection, "?", self.answer)
            with self.assertRaises(BrowserError):
                await self.browser.ask(selection, "?", self.answer)
            self.answer.assert_not_awaited()
            selection = Selection("work", engine.policy("work").revision)
            body.inner_text.side_effect = None
            body.inner_text.return_value = "a" * 6100
            self.assertEqual(await self.browser.ask(selection, "?", self.answer), "ok")
            self.answer.assert_awaited_once_with("?", "a" * 6000)

    @unittest.skipUnless(os.getenv("GHOSTCO_TEST_CHROMIUM") == "1", "opt-in Chromium")
    async def test_real_chromium_synthetic_profiles(self):
        self.engine.root.mkdir(mode=0o700)
        # Only synthetic, intercepted pages. No system browser profile or real account.
        with patch.object(self.engine, "isolated", return_value=True):
            for phase in ("seed", "restart"):
                for key in ("work", "personal", "public"):
                    # Follow the same shutdown order as the operator login and
                    # the HTTPS lab. Closing the last tab races profile storage.
                    persist = phase == "seed" and key != "public"
                    async with self.engine.context(key) as ctx, AsyncExitStack() as tabs:
                        page = (
                            await tabs.enter_async_context(self.engine.login_tab(ctx))
                            if persist
                            else ctx.pages[0]
                        )
                        await ctx.route(
                            "**/*",
                            lambda route: route.fulfill(
                                content_type="text/html", body="<body>fixture</body>"
                            ),
                        )
                        await page.goto("https://fixture.invalid/")
                        marker = await page.evaluate("localStorage.getItem('marker')")
                        witness_marker = None
                        if phase == "seed":
                            await page.evaluate("key => localStorage.setItem('marker',key)", key)
                            witness = await ctx.new_page()
                            await witness.goto("https://fixture.invalid/")
                            witness_marker = await witness.evaluate(
                                "localStorage.getItem('marker')"
                            )
                            if persist:
                                await page.close()
                            await witness.close()
                    # Keep assertion failures outside the production error redactor.
                    expected = key if phase == "restart" and key != "public" else None
                    self.assertEqual(marker, expected, (phase, key))
                    if phase == "seed":
                        self.assertEqual(witness_marker, key, (phase, key))

    @unittest.skipUnless(os.getenv("GHOSTCO_TEST_CHROMIUM") == "1", "opt-in Chromium")
    async def test_real_chromium_registered_read(self):
        engine = self.engine
        create = engine.context
        seen = []

        @asynccontextmanager
        async def intercepted(key):
            async with create(key) as ctx:

                async def fixture(route):
                    seen.append(route.request.url)
                    await route.fulfill(
                        content_type="text/html",
                        body=(
                            '<meta name="user-login" content="alice">'
                            "<body><p>notification</p><p hidden>hidden</p></body>"
                        ),
                    )

                await ctx.route("**/*", fixture)
                yield ctx

        with (
            patch.object(engine, "isolated", return_value=True),
            patch.object(engine, "context", intercepted),
        ):
            engine.save("work", "alice", True)
            selected = Selection("work", engine.policy("work").revision)
            self.assertEqual(await engine.inspect(selected, True), "notification")
            self.assertEqual(seen[0], URLS["work"])
            engine.save("work", "bob", True)
            with self.assertRaises(BrowserError):
                await engine.inspect(Selection("work", engine.policy("work").revision), True)

    async def test_last_moment_revocation(self):
        self.engine.save("public", "", True)
        selected = self.browser.select("public")

        async def revoke_before_answer(*args):
            self.engine.save("public", "", False)
            return "body"

        with (
            patch.object(self.browser._local, "inspect", revoke_before_answer),
            self.assertRaises(BrowserError),
        ):
            await self.browser.ask(selected, "?", self.answer)
        self.answer.assert_not_awaited()

        self.engine.save("public", "", True)
        selected = self.browser.select("public")
        with (
            patch.object(self.browser._local, "inspect", AsyncMock(return_value="body")),
            self.assertRaises(BrowserError),
        ):
            await self.browser.ask(selected, "?", revoke_before_answer)
