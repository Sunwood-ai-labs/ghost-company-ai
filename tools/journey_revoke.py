"""OP-03, part two. Run only in the disposable Ubuntu Mattermost lab."""

import asyncio
import os
import re
import secrets
from contextlib import suppress
from time import monotonic
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import BrowserType, async_playwright

from ghostco import cli
from ghostco.browser.engine import URLS, Engine
from ghostco.browser.management import Panel
from ghostco.config import Settings
from ghostco.mattermost import Mattermost
from ghostco.model import Model, ModelConfig
from tools.drive_evidence import record
from tools.lab_browser import certificate, check

QUESTION = "What is the code?"
DENIAL = "プロファイル、本人照合、設定の版、共有許可と権限分離を確認してください。"
SELECTED = "public を選択しました。"
ARGS = [
    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
    "--proxy-server=http://127.0.0.1:1",
    "--proxy-bypass-list=127.0.0.1",
    "--disable-background-networking",
    "--disable-quic",
]


async def exercise(mm, folder, output):
    async with asyncio.timeout(98):
        check(re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", mm.site))
        check(str(mm.client.base_url).rstrip("/") == mm.site)
        check(not any(folder.iterdir()) and output.is_dir())
        folder = folder.resolve()
        tls, pin = certificate(folder)
        home, workspace = folder / "state", folder / "workspace"
        workspace.mkdir()
        engine = Engine(home)
        engine.save("public", "", True)
        ModelConfig("http://127.0.0.1:1/v1", "op3-fixture").save(home)
        marker = "LAB" + secrets.token_hex(10)
        counts = {"fetch": 0, "model": 0}

        async def fixture(request):
            counts["fetch"] += 1
            return web.Response(
                text=f"<body>{marker}</body>",
                content_type="text/html",
                headers={"Cache-Control": "no-store"},
            )

        async def read(self, question, body):
            counts["model"] += 1
            check(question == QUESTION and body == marker)
            return body

        app = web.Application()
        app.router.add_get("/page", fixture)
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=2)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 0, ssl_context=tls).start()
            url = f"https://127.0.0.1:{runner.addresses[0][1]}/page"
            original = BrowserType.launch_persistent_context

            async def isolated(self, user_data_dir, **kwargs):
                check(not user_data_dir and kwargs["channel"] == "chrome")
                context = await original(
                    self,
                    user_data_dir,
                    **kwargs,
                    timeout=12000,
                    locale="en-US",
                    viewport={"width": 1366, "height": 768},
                    args=[*ARGS, f"--ignore-certificate-errors-spki-list={pin}"],
                )

                async def fixture_only(route):
                    if route.request.url == url:
                        await route.continue_()
                    else:
                        await route.abort()

                await context.route("**/*", fixture_only)
                return context

            ready = asyncio.Event()
            authenticate = Mattermost._authenticate

            async def authenticated(self, socket):
                await authenticate(self, socket)
                ready.set()

            env = dict(
                mm.cli_env(),
                GHOSTCO_HOME=str(home),
                GHOSTCO_WORKSPACE=str(workspace),
                GHOSTCO_BROWSER_CHANNEL="chrome",
                HOME=str(folder),
            )
            with (
                patch.dict(os.environ, env),
                patch.dict(URLS, public=url),
                patch.object(BrowserType, "launch_persistent_context", isolated),
                patch.object(Model, "read", read),
                patch.object(Mattermost, "_authenticate", authenticated),
            ):
                settings = Settings.environment()
                check(settings.home == home.resolve() and settings.site == mm.site)
                with cli.transport_tokens():
                    task = asyncio.create_task(cli.serve(settings, None))
                    try:
                        await asyncio.wait_for(ready.wait(), 12)
                        result = await journey(mm, engine, output, counts, marker)
                        check(not task.done())
                    finally:
                        task.cancel()
                        with suppress(asyncio.CancelledError):
                            await task
        finally:
            await runner.cleanup()
    print("PASS OP-03", result, flush=True)
    return result


async def journey(mm, engine, output, counts, marker):
    baseline = None

    async def command(text, root=""):
        seen = {p["id"] for p in await mm.posts()}
        sent = await mm.post(text, root)
        check(sent["user_id"] == mm.owner and sent["channel_id"] == mm.dm)
        thread = root or sent["id"]
        async with asyncio.timeout(18):
            for _ in range(90):
                posts = await mm.posts()
                if baseline is not None:
                    check(counts == baseline)
                for post in posts:
                    if (
                        post["id"] in seen
                        or post["user_id"] != mm.bot
                        or post["root_id"] != thread
                        or post["channel_id"] != mm.dm
                    ):
                        continue
                    msg = await record(mm, post)
                    if baseline is not None:
                        check(marker not in msg)
                    if (
                        not root
                        or post.get("props", {}).get("ghostco_kind") == "answer"
                        or re.search(r"(DONE|FAILED|UNKNOWN|EXPIRED|CANCELLED)　J-", msg)
                    ):
                        return thread, msg
                await asyncio.sleep(0.2)
        raise AssertionError("OP-03 missing reply")

    old, msg = await command("!profile public")
    check(SELECTED in msg)
    _, msg = await command("!check", old)
    check("DONE　J-" in msg and "登録ページを確認しました。" in msg)
    check(counts == {"fetch": 1, "model": 0})
    _, msg = await command("!ask " + QUESTION, old)
    check("DONE　J-" not in msg and marker in msg)
    check(counts == {"fetch": 2, "model": 1})
    baseline = counts.copy()
    started = await revoke(engine, output)
    _, msg = await command("!ask " + QUESTION, old)
    check("FAILED　J-" in msg and DENIAL in msg)
    old_seconds = monotonic() - started
    new, msg = await command("!profile public")
    check(new != old)
    selected = SELECTED in msg
    if selected:
        _, msg = await command("!ask " + QUESTION, new)
        check("FAILED　J-" in msg and DENIAL in msg)
    else:
        check("登録プロファイルと権限分離を確認してください。" in msg)
    new_seconds = monotonic() - started
    check(counts == baseline and not engine.policy("public").share)
    return {
        "old_denial_seconds": round(old_seconds, 3),
        "new_denial_seconds": round(new_seconds, 3),
        "new_selected": selected,
        "post_revoke_fetches": counts["fetch"] - baseline["fetch"],
        "post_revoke_model_calls": counts["model"] - baseline["model"],
    }


async def revoke(engine, output):
    panel = Panel(engine, 1)
    server = await asyncio.start_server(panel.handle, "127.0.0.1", 0, limit=8192)
    panel.host = "127.0.0.1:" + str(server.sockets[0].getsockname()[1])
    origin = "http://" + panel.host
    async with server, async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="chrome", args=ARGS, timeout=12000, chromium_sandbox=True
        )
        try:
            page = await browser.new_page(
                locale="en-US",
                viewport={"width": 1366, "height": 768},
                http_credentials={
                    "origin": origin,
                    "username": "admin",
                    "password": panel.password,
                },
                service_workers="block",
            )
            page.set_default_timeout(5000)

            async def panel_only(route):
                if route.request.url.startswith(origin + "/"):
                    await route.continue_()
                else:
                    await route.abort()

            await page.route("**/*", panel_only)
            form = page.locator("form:has(input[name=key][value=public])")

            async def capture(stage, enabled):
                check(await page.locator("html").get_attribute("lang") == "en")
                check(
                    await form.locator("em").inner_text()
                    == ("Sharing on" if enabled else "Sharing off")
                )
                check(await form.locator("input[name=share]").is_checked() == enabled)
                check(engine.policy("public").share == enabled)
                await form.scroll_into_view_if_needed()
                path = output / f"op3-panel-{stage}.png"
                check(not path.exists())
                await page.screenshot(path=path)

            check((await page.goto(origin + "/")).status == 200)
            await capture("before", True)
            started = monotonic()
            async with page.expect_navigation():
                await form.get_by_role("button", name="Revoke sharing", exact=True).click()
            check((await page.reload()).status == 200)
            await capture("after", False)
            return started
        finally:
            await browser.close()
