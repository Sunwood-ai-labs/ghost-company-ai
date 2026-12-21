"""Exercise the shipped calendar in a disposable offline Chrome session."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import runpy
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

TITLE = "Meadow sample"
EDIT = "Meadow revised"
CAL = "/api/agent/calendar"


def child(control):
    return runpy.run_path(str(Path(__file__).with_name("lab_native_host.py")))["child"](control)


def permitted(request, origin, expected):
    if not request.url.startswith(origin + "/"):
        return False
    if request.method == "GET":
        return True
    if not expected or request.method != "POST" or request.url != origin + CAL:
        return False
    data = request.post_data_json
    return isinstance(data, dict) and {
        k: v for k, v in data.items() if k not in ("from", "to")
    } == {"identity": "linden", **expected}


async def screen(origin, key, output):
    expected = {}
    start = (datetime.now(UTC) + timedelta(days=240)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    end = start + timedelta(hours=1)
    from playwright.async_api import async_playwright

    from tools.lab_native_host import require

    frames = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="chrome",
            timeout=8000,
            headless=True,
            args=[
                "--disable-background-networking",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        try:
            context = await browser.new_context(
                viewport={"width": 1366, "height": 820},
                locale="en-US",
                timezone_id="UTC",
                service_workers="block",
            )
            page = await context.new_page()
            page.set_default_timeout(5500)

            release_listing = asyncio.Event()
            release_listing.set()

            async def route_local(route):
                if permitted(route.request, origin, expected):
                    if route.request.url.split("?")[0] == origin + CAL:
                        await asyncio.wait_for(release_listing.wait(), 4)
                    await route.continue_()
                else:
                    await route.abort()

            await context.route("**/*", route_local)
            await context.route_web_socket("**/*", lambda ws: ws.close())

            async def capture(name, description):
                if output is None:
                    return
                body = await page.locator("body").inner_text()
                for private in (
                    key,
                    "token=",
                    os.getenv("USERNAME"),
                    os.getenv("USERPROFILE"),
                    "://",
                ):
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
                        "description": description,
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

            def calendar_read(response):
                return (
                    response.request.method == "GET" and response.url.split("?")[0] == origin + CAL
                )

            async def calendar(early_search=None):
                await (
                    page.locator("button.pg-me:visible")
                    .get_by_text("Linden", exact=True)
                    .first.wait_for()
                )
                if early_search:
                    # A fast user can type before the initial listing returns. Keep
                    # the real 200ms debounce pending while the first results open.
                    now = datetime.now(UTC)
                    await page.clock.install(time=now)
                    await page.clock.pause_at(now + timedelta(seconds=1))
                    release_listing.clear()
                try:
                    async with page.expect_response(calendar_read) as listing:
                        await page.locator("button.pg-new.cal").click()
                        if early_search:
                            await page.locator(".pc-find").fill(early_search)
                            release_listing.set()
                finally:
                    release_listing.set()
                require((await listing.value).ok, "calendar load")
                await page.locator(".pc-create").wait_for()
                if not early_search:
                    await page.locator(
                        ".pc-body :is(.pc-grid, .pc-month, .pc-year, .pc-sched)"
                    ).first.wait_for()

            async def write(button, action, **fields):
                expected.update(action=action, **fields)
                try:
                    async with page.expect_response(
                        lambda r: r.request.method == "POST" and r.url == origin + CAL
                    ) as pending:
                        await button.click()
                    response = await pending.value
                    require(response.ok, action)
                    return await response.json()
                finally:
                    expected.clear()

            async def search(title):
                async with page.expect_response(
                    lambda r: r.url.split("?")[0] == origin + "/api/app/found"
                ) as ready:
                    await page.reload(wait_until="domcontentloaded")
                require((await ready.value).ok, "app reload")
                if title == TITLE:
                    await calendar(early_search=title)
                else:
                    await calendar()
                    await page.locator(".pc-find").fill(title)

            async def reopen(title, stage, description):
                await search(title)
                hit = page.locator(".pc-found .hit").filter(has_text=title)
                await hit.wait_for()
                require(await hit.get_attribute("data-arg") == str(entry_id), "entry identity")
                require(float(await hit.get_attribute("data-start")) == start.timestamp(), "time")
                await capture(stage, description)
                async with page.expect_response(calendar_read) as selected:
                    await hit.click()
                day = await selected.value
                require(
                    day.ok
                    and any(
                        row.get("id") == entry_id and row.get("title") == title
                        for row in (await day.json())["entries"]
                    ),
                    "day view must contain the requested revision",
                )
                edit = page.locator(".pc-pop [data-edit]")
                await edit.wait_for()
                if title == TITLE:
                    await page.clock.fast_forward(250)
                    await page.clock.resume()
                    require(await edit.is_visible(), "pending search dismissed the opened entry")

            await calendar()
            await page.locator(".pc-create").click()
            title = page.locator("input[data-t]")
            save = page.locator("button[data-default]:visible")
            await title.fill(TITLE)
            await page.locator("input[data-s]").fill(start.strftime("%Y-%m-%dT%H:%M"))
            await page.locator("input[data-e]").fill(end.strftime("%Y-%m-%dT%H:%M"))
            await capture("01-create", "One-time task before saving, 240 days ahead in UTC")
            added = await write(
                save,
                "add",
                title=TITLE,
                kind="task",
                at=start.timestamp(),
                until=end.timestamp(),
                repeat=None,
                note="",
            )
            entry_id = added["result"]["id"]
            await reopen(TITLE, "02-created", "Saved task in search after reload")
            await page.locator(".pc-pop [data-edit]").click()
            await title.fill(EDIT)
            await write(save, "update", id=entry_id, title=EDIT)
            await reopen(EDIT, "03-edited", "Same task and time with revised title after reload")
            delete = page.locator(".pc-pop [data-delete]")
            removed = await write(delete, "remove", id=entry_id)
            require(all(e["id"] != entry_id for e in removed["entries"]), "removed")
            undo = page.locator(".toast.has-act").filter(has_text="Deleted").locator("button").first
            await undo.wait_for()
            await page.locator(".pc-ev").filter(has_text=EDIT).wait_for(state="hidden")
            await capture("04-deleted", "Deleted task with native Undo available")
            await write(undo, "restore", id=entry_id)
            await reopen(EDIT, "05-restored", "Undo restored the same task after reload")
            await write(delete, "remove", id=entry_id)
            await search(EDIT)
            await page.locator(".pc-found p").filter(has_text="0 matching entries").wait_for()
            require(await page.locator(".pc-found .hit").count() == 0, "still present")
            await capture("06-removed", "No matches after second deletion and reload")
            return {
                "frames": frames,
                "start_utc": start.isoformat(),
                "reloads": ["created", "edited", "restored", "removed"],
            }
        finally:
            await browser.close()


async def check(api, origin, key, pid, folder, output):
    from tools.lab_native_host import require

    require((await api.get("/api/host")).status_code == 401, "authentication")
    api.headers["X-Session-API-Key"] = key
    meta = (await api.get("/api/host")).raise_for_status().json()
    require(meta["pid"] == pid and meta["url"] == origin and meta["idle_limit"] == 120, "host")

    return await screen(origin, key, output)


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
                    async with asyncio.timeout(45):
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
