"""Open only the local sharing panel. The displayed addresses are never fetched."""

import asyncio
import json
import re
import tempfile
from pathlib import Path

from playwright.async_api import expect

from ghostco.browser import sources
from ghostco.browser.engine import Engine
from ghostco.browser.management import Panel
from tools.acceptance import require

EXAMPLE = {
    "python": {
        "start": "https://docs.python.org/ja/3/",
        "links": [
            "https://docs.python.org/ja/3/tutorial/index.html",
            "https://docs.python.org/ja/3/library/index.html",
            "https://docs.python.org/ja/3/whatsnew/index.html",
        ],
    }
}


async def exercise(browser, output):
    with tempfile.TemporaryDirectory(prefix="public-consent-") as folder:
        engine = Engine(Path(folder))
        engine.root.mkdir(mode=0o700)
        config = engine.root / "sources.json"
        config.write_text(json.dumps(EXAMPLE), encoding="utf8")
        panel = Panel(engine, 1)
        server = await asyncio.start_server(panel.handle, "127.0.0.1", 0, limit=8192)
        panel.host = "127.0.0.1:" + str(server.sockets[0].getsockname()[1])
        origin = "http://" + panel.host
        async with server, asyncio.timeout(30):
            context = await browser.new_context(
                locale="en-US",
                http_credentials={
                    "origin": origin,
                    "username": "admin",
                    "password": panel.password,
                },
                service_workers="block",
                viewport={"width": 1280, "height": 930},
            )

            async def local_only(route):
                if route.request.url.startswith(origin + "/"):
                    await route.continue_()
                else:
                    await route.abort()

            try:
                await context.route("**/*", local_only)
                page = await context.new_page()
                page.set_default_timeout(4800)
                await page.goto(origin + "/?lang=en")
                form = page.locator("form:has(input[name=key][value=public])")
                await form.locator("summary").click()
                await expect(form.locator("details code")).to_have_text("!profile public python")
                require(
                    await form.locator("details li").all_inner_texts()
                    == [EXAMPLE["python"]["start"], *EXAMPLE["python"]["links"]]
                )
                await form.locator("input[name=share]").check()
                async with page.expect_navigation():
                    await form.locator("button[value=save]").click()
                await expect(form.locator("em")).to_have_text("Sharing on")
                require(
                    engine.policy("public").catalog == sources.load(Path(folder), "python").revision
                )
                await form.locator("summary").click()
                await form.scroll_into_view_if_needed()
                require(
                    await form.locator("details li").evaluate_all(
                        "items => items.every(el=>el.clientHeight <= parseFloat(getComputedStyle(el).lineHeight)+1)"
                    )
                )
                if output is not None:
                    target = output / "office-public-pages.png"
                    require(not target.exists())
                    text = await form.inner_text()
                    require(
                        panel.password not in text and panel.nonce not in text and "@" not in text
                    )
                    await form.screenshot(path=target, scale="device")
                await page.set_viewport_size({"width": 390, "height": 844})
                await page.goto(origin + "/?lang=ja")
                await form.locator("summary").click()
                require(await form.evaluate("(e)=>e.scrollWidth<=e.clientWidth+1"))
                async with page.expect_navigation():
                    await form.locator("button[value=revoke]").click()
                await expect(form.locator("em")).to_have_text("共有オフ")
                require(not engine.policy("public").share)
                print(
                    "PASS explicit registered sites in desktop and narrow sharing controls",
                    flush=True,
                )
            finally:
                await context.close()


async def check_thread(mm, browser, output):
    """A real check-only DM on the disposable company. Use an offline index."""
    from unittest.mock import patch

    from ghostco import briefs
    from ghostco.config import Settings
    from tools.lab_briefs import _thread
    from tools.lab_dm_only import listen
    from tools.lab_office import until
    from tools.lab_office_screen import lab_session

    with tempfile.TemporaryDirectory(prefix="registered-dm-") as tmp:
        cfg = Settings(Path(tmp) / "home", Path(tmp) / "work", mm.site, mm.owner, mm.token)
        cfg.workspace.mkdir()
        directory = cfg.home / "browser"
        directory.mkdir(parents=True, mode=0o700)
        (directory / "sources.json").write_text(json.dumps(EXAMPLE), encoding="utf8")
        index = b'<main><a href="tutorial/index.html">Tutorial</a><a href="whatsnew/index.html">News</a></main>'
        expected = briefs.page_links(
            "python", {1: "/ja/3/tutorial/index.html", 3: "/ja/3/whatsnew/index.html"}
        )

        async with asyncio.timeout(58), listen(mm, cfg):
            root = await mm.post("!profile public python")
            require(
                root["user_id"] == mm.owner and root["channel_id"] == mm.dm and not root["root_id"]
            )

            async def received(count):
                replies = [
                    row
                    for row in await mm.posts()
                    if row["root_id"] == root["id"]
                    and row["user_id"] == mm.bot
                    and row["channel_id"] == mm.dm
                ]
                return (
                    max(replies, key=lambda item: item["create_at"])
                    if len(replies) == count
                    else None
                )

            selected = await until(lambda: received(1), 15)
            require(selected["props"]["ghostco_brief"] == "help")
            with (
                patch("ghostco.browser.visits.public_address", return_value="8.8.8.8"),
                patch("ghostco.browser.visits.download", return_value=index) as fetch,
            ):
                await mm.post("!check", root["id"])
                menu = await until(lambda: received(2), 25)
                fetch.assert_awaited_once_with(EXAMPLE["python"]["start"], "8.8.8.8")
            props = menu["props"]
            require(props["ghostco_reader"] == mm.owner and props["ghostco_brief"] == "help")
            require(
                (menu["message"], props["ghostco_alt"]) == expected.localize(props["ghostco_lang"])
            )
            require(not props.get("ghostco_drive") and not menu.get("file_ids"))
        context = await browser.new_context(
            viewport={"width": 1280, "height": 950}, service_workers="block", locale="ja-JP"
        )
        try:
            await lab_session(mm, context)
            page = await context.new_page()
            page.set_default_timeout(11500)
            post = await _thread(page, mm, menu)
            node = post.locator("xpath=..").locator(".gc-rich.gc-brief.gc-help:visible")
            await expect(node.locator(".gc-chat-command")).to_have_text("!ask [1]")
            await expect(node).to_contain_text("/ja/3/whatsnew/index.html")
            await expect(node).not_to_contain_text("[2]")
            await expect(node.locator("a,button")).to_have_count(0)
            require(await node.evaluate("el=>el.scrollWidth<=el.clientWidth+1"))
            thread = page.locator("#threadViewerScrollContainer")
            await expect(thread).to_contain_text("!profile public python")
            if output is not None:
                text = await thread.inner_text()
                require(
                    not re.search(
                        r"!(?:approve|reject)|[a-z0-9]{26}|https?://|[a-f0-9]{8}\b",
                        text,
                        re.IGNORECASE,
                    )
                )
                await thread.screenshot(path=output / "office-public-menu.png")
            print(
                "PASS owner DM, registered links 1 and 3 in Chrome, no external fetch", flush=True
            )
        finally:
            await context.close()
