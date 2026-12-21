"""Real Mattermost sessions in disposable, sandboxed Chrome profiles."""

import asyncio
import secrets
import tempfile
import traceback
from pathlib import Path
from unittest.mock import patch

import httpx
from aiohttp import web
from playwright.async_api import BrowserType

from ghostco.browser import Browser, BrowserError, Selection, broker
from ghostco.browser.engine import URLS, Engine
from tools.lab_browser import certificate
from tools.lab_mattermost import Lab, check, lab, local_site


async def exercise(mm: Lab):
    check(
        mm.site == local_site(mm.site.removeprefix("http://"))
        and str(mm.client.base_url).rstrip("/") == mm.site
        and not mm.client.cookies
        and mm.admin,
        "expected fresh local lab",
    )
    with tempfile.TemporaryDirectory(prefix="gc-accounts-") as temp:
        root = Path(temp).resolve()
        async with asyncio.timeout(105):
            await run_profiles(mm, root)
    check(not root.exists(), "temporary profiles remain")
    print("PASS GC-05 real account isolation, public reset and stale grants", flush=True)


async def run_profiles(mm, root):
    engine = Engine(root)
    browser = Browser(root)
    engine.root.mkdir(mode=0o700)
    names = {key: key + secrets.token_hex(5) for key in ("work", "personal")}
    passwords = {key: secrets.token_hex(20) + "aA3!" for key in names}
    ids = {}
    for key, name in names.items():
        user = await mm.api(
            "/users",
            {"email": name + "@example.com", "username": name, "password": passwords[key]},
            token="",
        )
        check(user["roles"].split() == ["system_user"], "expected ordinary user")
        ids[key] = user["id"]
    check(len(set(ids.values())) == 2, "duplicate users")

    visits = []
    calls = []

    async def login(request):
        # Forward the browser's password exchange. Never supply an API token or mint cookies.
        async with httpx.AsyncClient(base_url=mm.site, trust_env=False, timeout=8) as client:
            result = await client.post(
                "/api/v4/users/login",
                json=await request.json(),
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
        if result.status_code != 200:
            return web.Response(status=403)
        response = web.json_response({"id": result.json()["id"]})
        for cookie in result.headers.get_list("set-cookie"):
            response.headers.add("Set-Cookie", cookie)
        return response

    async def identity(request):
        # A new client per lookup prevents an upstream cookie jar from hiding profile leaks.
        async with httpx.AsyncClient(base_url=mm.site, trust_env=False, timeout=8) as client:
            result = await client.get(
                "/api/v4/users/me",
                headers={
                    "Cookie": request.headers.get("Cookie", ""),
                    "X-Requested-With": "XMLHttpRequest",
                },
            )
        headers = {"Cache-Control": "no-store"}
        if result.status_code == 401:
            visits.append(None)
            return web.Response(text="anonymous", headers=headers)
        check(result.status_code == 200, "identity lookup failed")
        user = result.json()
        uid, name = user["id"], user["username"]
        check(any(uid == ids[k] and name == names[k] for k in names), "unknown account")
        visits.append(uid)
        return web.Response(
            text=f'<meta name="user-login" content="{name}"><body>{uid}</body>',
            content_type="text/html",
            headers=headers,
        )

    app = web.Application()
    app.router.add_post("/login", login)
    app.router.add_get("/page", identity)
    tls, pin = certificate(root)
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=3)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0, ssl_context=tls).start()
        url = f"https://127.0.0.1:{runner.addresses[0][1]}/page"
        launch = BrowserType.launch_persistent_context

        async def temporary(self, folder, **kwargs):
            check(not folder or Path(folder).parent == engine.root, "unexpected profile")
            return await launch(
                self,
                folder,
                **kwargs,
                timeout=15000,
                args=[
                    f"--ignore-certificate-errors-spki-list={pin}",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                    "--proxy-server=http://127.0.0.1:1",
                    "--proxy-bypass-list=127.0.0.1",
                    "--disable-background-networking",
                    "--disable-quic",
                ],
            )

        async def transport(selection, op):
            return await broker.dispatch(engine, [op, selection.profile_id, selection.revision])

        async def answer(question, body):
            calls.append(body)
            return "ok"

        async def visit(page, expected):
            visits.clear()
            response = await page.goto(url, timeout=8000)
            check(response and response.ok and visits == [expected], "wrong session")
            check(
                await page.locator("body").inner_text() == (expected or "anonymous"), "wrong body"
            )

        async def authenticate(profile, account, previous=None):
            async with engine.context(profile) as ctx, engine.login_tab(ctx) as page:
                await visit(page, previous)
                uid = await page.evaluate(
                    """async data => {
                        const r = await fetch('/login', {method:'POST',
                            headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
                        return r.ok ? (await r.json()).id : null;
                    }""",
                    {"login_id": names[account], "password": passwords[account]},
                )
                check(uid == ids[account], "password login failed")
                await visit(page, uid)
                await page.close()

        async def select(key):
            engine.save(key, names[key], True)
            return Selection(key, await broker.dispatch(engine, ["select", key, ""]))

        async def accepted(selection):
            visits.clear()
            calls.clear()
            expected = [ids[selection.profile_id]]
            check(await browser.ask(selection, "?", answer) == "ok", "grant failed")
            check(visits == calls == expected, "cross-profile data")

        async def denied(selection, expected):
            visits.clear()
            calls.clear()
            try:
                await browser.ask(selection, "?", answer)
            except BrowserError as error:
                check(error.__context__ is None and visits == expected and not calls, "bad denial")
            else:
                raise AssertionError("unexpected model access")

        with (
            patch.dict(URLS, dict.fromkeys(URLS, url), clear=True),
            patch.object(engine, "isolated", return_value=True),
            patch.object(browser, "_run", transport),
            patch.object(BrowserType, "launch_persistent_context", temporary),
        ):
            for key in names:
                print(f"STEP verify {key} session", flush=True)
                await authenticate(key, key)
            work, personal = await select("work"), await select("personal")
            await accepted(work)
            await accepted(personal)
            await authenticate("public", "work")
            async with engine.context("public") as ctx:
                await visit(ctx.pages[0], None)

            engine.save("work", names["work"], False)
            await denied(work, [])
            fresh = await select("work")
            await denied(work, [])
            await accepted(fresh)
            await authenticate("work", "personal", ids["work"])
            await denied(fresh, [ids["personal"]])
            await accepted(personal)
    finally:
        await runner.cleanup()


def diagnosis(error: Exception) -> str:
    """Show the failure site behind the DM-safe BrowserError without exception text."""
    parts = []
    for _ in range(3):
        sites = " ".join(
            f"{frame.name}:{frame.lineno}"
            for frame in traceback.extract_tb(error.__traceback__)
            if frame.filename == __file__
        )
        parts.append(f"{type(error).__name__} at {sites}".rstrip())
        if not isinstance(error.__context__, Exception):
            break
        error = error.__context__
    return " <- ".join(parts)


async def main():
    async with lab() as mm:
        await exercise(mm)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - redact credentials and driver details
        raise SystemExit(f"Account lab failed {diagnosis(exc)}") from None
