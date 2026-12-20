"""Disposable AT-12/13 lab. Run with the browser and test extras installed."""

import asyncio
import base64
import hashlib
import secrets
import ssl
import subprocess
import tempfile
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import BrowserType, Locator

from ghostco.browser import Browser, BrowserError, Selection, broker
from ghostco.browser.engine import URLS, Engine


def check(ok):
    if not ok:
        raise AssertionError("lab condition failed")


def certificate(root):
    def openssl(*args, data=None):
        return subprocess.run(
            ["openssl", *args], input=data, capture_output=True, timeout=10, check=True
        ).stdout

    key, cert = root / "key.pem", root / "cert.pem"
    openssl(
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "1",
        "-subj",
        "/CN=127.0.0.1",
        "-addext",
        "subjectAltName=IP:127.0.0.1",
        "-keyout",
        key,
        "-out",
        cert,
    )
    public = openssl("x509", "-in", cert, "-pubkey", "-noout")
    der = openssl("pkey", "-pubin", "-outform", "DER", data=public)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    return context, base64.b64encode(hashlib.sha256(der).digest()).decode("ascii")


async def exercise(root, tls, pin):
    origin = web.Application()
    engine = Engine(root)
    browser = Browser(root)
    accounts = {"work": "alice", "personal": "bob", "public": "guest"}
    sessions = {key: secrets.token_hex(20) for key in accounts}
    identities = {sessions[k]: v for k, v in accounts.items()}
    visits = []
    calls = []
    mode = "normal"

    async def handle(request):
        path = request.path
        who = identities.get(request.cookies.get("session"))
        if path == "/favicon.ico":
            return web.Response(status=204)
        visits.append((path, who))
        if path.startswith("/login/"):
            response = web.Response(text="ok")
            response.set_cookie(
                "session",
                sessions[path.split("/")[-1]],
                secure=True,
                httponly=True,
                max_age=600,
                samesite="Lax",
            )
            return response
        if mode == "redirect" and path == "/page":
            raise web.HTTPFound("/other")
        if mode == "mismatch":
            who = accounts["personal"]
        elif mode == "expired":
            who = None
        meta = f'<meta name="user-login" content="{who}">' if who else ""
        script = (
            "<script>history.replaceState(null, '', '/other')</script>" if mode == "url" else ""
        )
        return web.Response(
            text=f"{meta}{script}<body>fixture-{who}<span hidden>hidden</span></body>",
            content_type="text/html",
            headers={"Cache-Control": "no-store"},
        )

    origin.router.add_get("/{path:.*}", handle)

    runner = web.AppRunner(origin, access_log=None, shutdown_timeout=3)
    await runner.setup()
    try:
        site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=tls)
        await site.start()
        base = f"https://127.0.0.1:{runner.addresses[0][1]}"
        urls = dict.fromkeys(accounts, base + "/page")
        launch = BrowserType.launch_persistent_context

        async def temporary(self, folder, **kwargs):
            check(not folder or Path(folder).parent == engine.root)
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

        async def rejected(selection, expected):
            visits.clear()
            calls.clear()
            try:
                await browser.ask(selection, "?", answer)
            except BrowserError as error:
                # A wrapped driver failure must never count as a policy refusal.
                check(error.__context__ is None and not calls and visits == expected)
            else:
                raise AssertionError("unexpected grant")

        with (
            patch.dict(URLS, urls, clear=True),
            patch.object(engine, "isolated", return_value=True),
            patch.object(browser, "_run", transport),
            patch.object(BrowserType, "launch_persistent_context", temporary),
        ):
            engine.root.mkdir(mode=0o700)
            for restart in (False, True):
                for key, account in accounts.items():
                    visits.clear()
                    async with engine.context(key) as ctx, AsyncExitStack() as tabs:
                        page = (
                            await tabs.enter_async_context(engine.login_tab(ctx))
                            if not restart and key != "public"
                            else ctx.pages[0]
                        )
                        page.set_default_timeout(8000)
                        expected = account if restart and key != "public" else None
                        path = "/page" if restart else "/login/" + key
                        response = await page.goto(base + path)
                        check(response and response.ok and visits == [(path, expected)])
                        marker = await page.evaluate("localStorage.getItem('marker')")
                        if marker != expected:
                            print(
                                f"AT-12 marker mismatch profile={key} restart={restart}"
                                f" missing={marker is None}",
                                flush=True,
                            )
                        check(marker == expected)
                        if not restart:
                            await page.evaluate("v => localStorage.setItem('marker', v)", account)
                            check(await page.evaluate("localStorage.getItem('marker')") == account)
                            await page.goto(base + "/page")
                            check(visits[-1] == ("/page", account))
                            # The login UI closes its tab before the persistent context.
                            # Check visibility in a second renderer, then follow that order.
                            witness = await ctx.new_page()
                            await witness.goto(base + "/page")
                            check(visits[-1] == ("/page", account))
                            check(
                                await witness.evaluate("localStorage.getItem('marker')") == account
                            )
                            await page.close()
                            await witness.close()
            print("AT-12: independent sessions and public reset passed", flush=True)

            async def grant(key):
                engine.save(key, accounts[key], True)
                revision = await broker.dispatch(engine, ["select", key, ""])
                selected = Selection(key, revision)
                calls.clear()
                visits.clear()
                check(await browser.ask(selected, "?", answer) == "ok")
                check(calls == ["fixture-" + accounts[key]])
                check(visits == [("/page", accounts[key])])
                return selected

            await grant("personal")
            old = await grant("work")
            normal = [("/page", accounts["work"])]
            for mode in ("mismatch", "expired", "redirect", "url"):
                expected = normal + [("/other", accounts["work"])] if mode == "redirect" else normal
                await rejected(old, expected)
                print(f"AT-13: {mode} denied, model calls=0", flush=True)

            mode = "normal"
            read = Locator.inner_text
            retrieved = []

            async def revoke(locator, **kwargs):
                body = await read(locator, **kwargs)
                retrieved.append(body)
                engine.save("work", accounts["work"], False)
                return body

            with patch.object(Locator, "inner_text", revoke):
                await rejected(old, normal)
            check(retrieved == ["fixture-" + accounts["work"]] and not engine.policy("work").share)
            print("AT-13: revoked during read, model calls=0", flush=True)
            fresh = await grant("work")
            check(old != fresh)
            await rejected(old, [])
            print("AT-13: stale selection denied before navigation, model calls=0", flush=True)
    finally:
        await runner.cleanup()


async def main():
    with tempfile.TemporaryDirectory(prefix="gc-browser-") as temp:
        root = Path(temp).resolve()
        async with asyncio.timeout(150):
            await exercise(root, *certificate(root))
    check(not root.exists())
    print("AT-12/13 browser lab passed, temporary files removed")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - redact browser and certificate errors
        cause = exc.__context__ or exc
        trace = cause.__traceback__
        lines = []
        for _ in range(20):
            if trace is None:
                break
            if trace.tb_frame.f_code.co_filename == __file__:
                lines.append(trace.tb_lineno)
            trace = trace.tb_next
        raise SystemExit(f"Browser lab failed ({type(cause).__name__}, lines={lines})") from None
