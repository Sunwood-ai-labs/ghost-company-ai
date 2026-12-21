"""Offline native sidebar and denial rehearsal. No action is attached to the request."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import runpy
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from threading import Thread

NOTES = "Garden notes"
REVIEW = "Label review"
REASON = "Keep the original label."
TARGET = "Meadow sample"


def child(control):
    # The native interpreter uses -I -S. Load only the sibling lab entry point.
    host = runpy.run_path(str(Path(__file__).with_name("lab_native_host.py")))
    sys.addaudithook(host["guard"])
    from harness.host.server import HostServer

    original = HostServer.start_background

    def start(server):
        original(server)
        life = server.background["agent"].life("linden")
        notes = life.chats.new(NOTES)
        life.chats.record(notes, "reply", text="Three sample labels are ready.")
        review = life.chats.new(REVIEW)

        def request():
            # A bounded real waiter with no tool, command, or execution continuation.
            state, reason = life.approvals.ask(
                review,
                "Rename a sample label",
                target=TARGET,
                title={"en": "Rename a sample label"},
                timeout=45,
            )
            if state == "rejected" and reason == REASON:
                Path("denied").touch()

        Thread(target=request, name="sample-label", daemon=True).start()

    HostServer.start_background = start
    return host["child"](control)


def permitted(request, origin, ticket):
    if not request.url.startswith(origin + "/"):
        return False
    path = request.url.split("?", 1)[0]
    if request.method == "GET" or path != origin + "/api/agent/approvals":
        return True
    data = request.post_data_json
    return (
        request.method == "POST"
        and isinstance(data, dict)
        and data.get("accept") is False
        and data.get("id") == ticket
        and data.get("identity") == "linden"
        and data.get("reason") == REASON
    )


async def screen(origin, key, ticket, output):
    from playwright.async_api import async_playwright

    from tools.lab_native_host import require

    frames = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None,
            headless=True,
            args=[
                "--disable-background-networking",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        try:
            context = await browser.new_context(
                viewport={"width": 1366, "height": 820}, locale="en-US", service_workers="block"
            )
            page = await context.new_page()
            page.set_default_timeout(5500)

            async def route_local(route):
                if permitted(route.request, origin, ticket["id"]):
                    await route.continue_()
                else:
                    await route.abort()

            await context.route("**/*", route_local)
            await context.route_web_socket("**/*", lambda ws: ws.close())

            async def capture(name):
                if output is None:
                    return
                body = await page.locator("body").inner_text()
                for private in (key, "token=", os.getenv("USERNAME"), os.getenv("USERPROFILE")):
                    require(
                        not private or private.casefold() not in body.casefold(), "private data"
                    )
                png = await page.screenshot(animations="disabled")
                filename = name + ".png"
                with (output / filename).open("xb") as stream:
                    stream.write(png)
                frames.append(
                    {
                        "file": filename,
                        "captured_utc": datetime.now(UTC).isoformat(),
                        "app": "Ghost native operator console",
                        "browser": browser.version,
                        "stage": name,
                        "synthetic": True,
                        "sha256": hashlib.sha256(png).hexdigest(),
                        "width": 1366,
                        "height": 820,
                    }
                )

            async with page.expect_response(
                lambda r: r.url.split("?")[0] == origin + "/api/app/found"
            ) as fresh:
                response = await page.goto(origin + "/?token=" + key, wait_until="domcontentloaded")
            require(response.status == 200, "console")
            if (await (await fresh.value).json()).get("needed"):
                await page.locator("button[data-later]").click()
            await (
                page.locator("button.pg-me:visible")
                .get_by_text("Linden", exact=True)
                .first.wait_for()
            )
            notes = page.locator("button.pg-chat:visible").filter(has_text=NOTES)
            review = page.locator("button.pg-chat:visible").filter(has_text=REVIEW)
            await notes.click()
            await page.get_by_text("Three sample labels are ready.", exact=True).first.wait_for()
            await review.wait_for()
            require(await review.get_attribute("data-arg") == ticket["chat"], "wrong chat")
            await capture("01-chats")
            await review.click()
            await (
                page.locator('button.pg-chat[aria-current="page"]')
                .filter(has_text=REVIEW)
                .wait_for()
            )
            card = page.locator(f'.card.ask[data-approval-id="{ticket["id"]}"]:visible')
            await card.locator('[data-act="decline-why"]').wait_for()
            bar = page.locator(".pg-approval-bar")
            await bar.get_by_text("Approval waiting", exact=True).wait_for()
            await page.get_by_text("Loading…", exact=True).first.wait_for(state="hidden")
            await capture("02-pending")
            await card.locator('[data-act="decline-why"]').click()
            await card.locator(".why input").fill(REASON)
            async with page.expect_response(
                lambda r: r.request.method == "POST" and r.url == origin + "/api/agent/approvals"
            ) as answer:
                await card.locator('[data-act="decline"]').click()
            result = await (await answer.value).json()
            require(
                result["id"] == ticket["id"]
                and result["state"] == "rejected"
                and result["handled_elsewhere"] is False,
                "denial not applied",
            )
            await card.get_by_text("Declined", exact=True).wait_for()
            await notes.click()
            await page.get_by_text("Three sample labels are ready.", exact=True).first.wait_for()
            await review.click()
            await card.get_by_text("Declined", exact=True).wait_for()
            await card.get_by_text(REASON, exact=False).wait_for()
            await bar.wait_for(state="hidden")
            await page.get_by_text("needs approval", exact=True).first.wait_for(state="hidden")
            await page.get_by_text("Loading…", exact=True).first.wait_for(state="hidden")
            await capture("03-declined")
            return frames
        finally:
            await browser.close()


async def check(api, origin, key, pid, folder, output):
    from tools.lab_native_host import require

    require((await api.get("/api/host")).status_code == 401, "authentication")
    api.headers["X-Session-API-Key"] = key
    meta = (await api.get("/api/host")).raise_for_status().json()
    require(meta["pid"] == pid and meta["url"] == origin and meta["idle_limit"] == 120, "host")

    async def pending():
        response = await api.get("/api/agent/approvals", params={"identity": "linden"})
        return response.raise_for_status().json()["pending"]

    tickets = await pending()
    if not tickets:
        # The host may start accepting requests just before the waiter registers.
        await asyncio.sleep(0.2)
        tickets = await pending()
    require(
        len(tickets) == 1 and tickets[0]["state"] == "waiting" and tickets[0]["target"] == TARGET,
        "sample request",
    )
    frames = await screen(origin, key, tickets[0], output)
    require(
        await pending() == [] and (folder / "denied").is_file(), "waiter did not receive denial"
    )
    return {
        "chats": 2,
        "pending_before": 1,
        "pending_after": 0,
        "decision": "rejected",
        "waiter_confirmed": True,
        "unauthenticated": 401,
        "frames": frames,
    }


async def exercise(root, output=None):
    import httpx

    from ghostco import native
    from tools.lab_native_host import require

    with tempfile.TemporaryDirectory(prefix="ghost-console-") as base:
        folder = Path(base).resolve()
        env = native.environment(folder)
        env["PATH"] = env["TEMP"]
        path = folder / "harness" / "host" / "host.json"
        control = Path(native.__file__).with_name("native_console.py")
        proc = await asyncio.create_subprocess_exec(
            *native.command(root, "--host", str(control), script=Path(__file__)),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
            cwd=folder,
            **({"creationflags": 0x08000000} if os.name == "nt" else {}),
        )
        try:
            head = await asyncio.wait_for(proc.stdout.readline(), timeout=18)
            if not head:
                raise RuntimeError("native console failed to start")
            announce = json.loads(head)
            from ghostco.native_console import _address

            state = _address(path)
            require(
                state
                and state["pid"] == proc.pid == announce["pid"]
                and state["url"] == announce["host"],
                "wrong process",
            )
            async with httpx.AsyncClient(base_url=state["url"], trust_env=False, timeout=6) as api:
                try:
                    async with asyncio.timeout(70):
                        result = await check(
                            api, state["url"], state["token"], proc.pid, folder, output
                        )
                finally:
                    await api.post(
                        "/api/host/stop",
                        headers={"X-Session-API-Key": state["token"]},
                        json={"force": True},
                    )
                    await asyncio.wait_for(proc.wait(), timeout=12)
            require(
                proc.returncode == 0 and not path.exists() and not (folder / "attempt").exists(),
                "shutdown",
            )
            return {**result, "stopped": True}
        finally:
            if proc.returncode is None:
                proc.kill()
                await asyncio.wait_for(proc.wait(), timeout=5)


def run():
    from ghostco.native import checked

    root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    saved = os.getenv("GHOSTCO_SCREEN_DIR")
    output = Path(saved) if saved else None
    if output:
        output.mkdir(parents=True, exist_ok=True)
    result = asyncio.run(exercise(root, output))
    if output:
        with (output / "manifest.json").open("x", encoding="utf8") as stream:
            json.dump(result, stream, indent=2)
    print(json.dumps(result))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--host"]:
        raise SystemExit(child(sys.argv[2]))
    run()
