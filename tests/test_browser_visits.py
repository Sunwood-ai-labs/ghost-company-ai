"""Exercise the public desktop reader without the owner's browsing session."""

import json
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ghostco.browser import Browser, BrowserError

START = "https://docs.python.org/ja/3/"
TARGET = START + "tutorial/index.html"
HOME = """<!doctype html><title>Manual</title><h1>Python manual</h1>
<a hidden href="tutorial/index.html">hidden</a>
<a href="tutorial/index.html">Tutorial</a>
<a href="private.html">other link</a><img src="track.png">
<script>document.body.innerText="do not run"</script>"""
SECOND = """<nav><h1>Site index</h1>Do not summarize menus</nav>
<main><h1>Python Tutorial</h1><p>Work with lists.</p><p hidden>secret</p></main>"""


class RegisteredBrowserTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.browser = Browser(self.home)
        self.engine = self.browser._local
        self.engine.root.mkdir(exist_ok=True)
        self.file = self.engine.root / "sources.json"
        self.file.write_text(json.dumps({"python": {"start": START, "links": [TARGET]}}))
        self.engine.save("public", "", True)
        self.answer = AsyncMock(return_value="List operations.")

    async def test_only_the_operator_can_choose_a_destination(self):
        for key in ("public " + START, "public ../python", "work python", "public absent"):
            with self.subTest(key=key), self.assertRaises(BrowserError):
                self.browser.select(key)
        selection = self.browser.select("public python")
        with patch.object(self.engine, "context") as launch:
            for request in ("[0] test", "[2] test", "[-1] other", "[01] other", "[1]", "[1]bad"):
                with self.subTest(request=request), self.assertRaises(BrowserError):
                    await self.browser.ask(selection, request, self.answer)
            self.file.write_text(self.file.read_text() + " ")
            with self.assertRaises(BrowserError):
                await self.browser.check(selection)
            launch.assert_not_called()
        self.answer.assert_not_awaited()

    async def test_revoke_before_launch_blocks_sharing(self):
        selected = self.browser.select("public python")
        self.engine.save("public", "", False)
        with patch.object(self.engine, "context") as launch:
            for selection in (selected, self.browser.select("public python")):
                with self.assertRaises(BrowserError):
                    await self.browser.ask(selection, "title?", self.answer)
            launch.assert_not_called()
        self.answer.assert_not_awaited()

    async def test_private_and_mixed_dns_answers_never_start_a_browser(self):
        selected = self.browser.select("public python")
        ips = ["127.0.0.1", "192.168.0.3", "169.254.0.1", "::1", "::ffff:192.168.1.2"]
        for ip in ips:
            records = [
                (0, 0, 0, "", ("8.8.8.8", 443)),
                (0, 0, 0, "", (ip, 443)),
            ]
            with (
                self.subTest(ip=ip),
                patch.object(socket, "getaddrinfo", return_value=records),
                patch.object(self.engine, "context") as launch,
                self.assertRaises(BrowserError),
            ):
                await self.browser.ask(selected, "title?", self.answer)
            launch.assert_not_called()
        self.answer.assert_not_awaited()

    @unittest.skipUnless(os.getenv("GHOSTCO_TEST_CHROMIUM") == "1", "requires Chromium")
    async def test_registered_link_is_clicked_in_chromium(self):
        selected = self.browser.select("public python")
        visits = []

        async def page(url, address):
            visits.append(url)
            return {START: HOME, TARGET: SECOND}[url].encode()

        with (
            patch("ghostco.browser.visits.public_address", return_value="8.8.8.8"),
            patch("ghostco.browser.visits.download", side_effect=page),
        ):
            menu = await self.browser.check(selected)
            self.assertIn("[1]", menu.ja)
            self.assertIn("`!ask [1]`", menu.ja)
            self.assertIn("`!ask [1]`", menu.en)
            self.assertIn("tutorial/index.html", menu.en)
            self.assertNotIn("private", menu.ja)
            self.assertEqual(visits, [START])
            self.answer.assert_not_awaited()
            reply = await self.browser.ask(selected, "[1] What is covered?", self.answer)
            self.assertEqual(visits, [START, START, TARGET])
            self.assertIn("**Heading**", reply)
            self.assertIn("Python Tutorial", reply)
            self.assertNotIn("Site index", reply)
            self.assertIn("List operations.", reply)
            self.assertIn("tutorial/index.html", reply)
            question, body = self.answer.await_args.args
            self.assertEqual(question, "What is covered?")
            self.assertIn("Work with lists.", body)
            self.assertNotIn("secret", body)
            self.assertNotIn("Do not summarize menus", body)
            self.assertNotIn("other link", body)
            self.assertEqual(self.engine.active, set())

    @unittest.skipUnless(os.getenv("GHOSTCO_TEST_CHROMIUM") == "1", "requires Chromium")
    async def test_no_traversal_if_link_is_absent_or_document_requests_navigation(self):
        selected = self.browser.select("public python")
        for doc in (
            '<a href="tutorial/index.html" hidden>Hidden</a>',
            '<a href="https://other.invalid/tutorial/index.html">Tutorial</a>',
            '<a href="tutorial/index.html" target="_blank">Tutorial</a>',
            '<a href="tutorial/index.html" download>Download</a>',
            '<meta http-equiv="refresh" content="0;url=/other"><a href="tutorial/index.html">Link</a>',
        ):
            with (
                self.subTest(doc=doc),
                patch("ghostco.browser.visits.public_address", return_value="8.8.8.8"),
                patch("ghostco.browser.visits.download", return_value=doc.encode()) as fetch,
                self.assertRaises(BrowserError),
            ):
                await self.browser.ask(selected, "[1] Read", self.answer)
            fetch.assert_awaited_once_with(START, "8.8.8.8")
        self.answer.assert_not_awaited()
