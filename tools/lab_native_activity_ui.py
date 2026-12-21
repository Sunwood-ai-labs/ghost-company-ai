"""Read synthetic calendar history in offline Chrome, without starting a Life."""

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


def main(action, idle):
    """Control callback from lab_native_host.child, after its isolation checks."""
    from unittest.mock import patch

    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life, Service

    def forbidden(*args, **kwargs):
        Path("attempt").touch()
        raise RuntimeError("Life startup forbidden")

    with patch.object(Life, "start", forbidden):
        residents = {name: Life(Identity(name, create=False)) for name in ("linden", "maple")}
        try:
            cal = residents["linden"].calendar
            day = int(sys.argv[3])
            for offset, hour, fields in samples():
                start = day + offset * 86400 + hour * 3600
                cal.log(time=start, start=start, end=start + 3600, **fields)
            # The normal lookup starts a worker and Commons. Supply dormant objects only.
            with patch.object(Service, "life", lambda self, name: residents[name]):
                status = runpy.run_path(sys.argv[2])["main"](action, idle)
            if any(resident.alive for resident in residents.values()):
                raise RuntimeError("unexpected running Life")
            return status
        finally:
            for resident in residents.values():
                resident.chats.close()


def samples():
    return [
        (-1, 10, {"kind": "turn", "who": "own", "title": "Earlier sample", "outcome": "done"}),
        (0, 9, {"kind": "turn", "who": "own", "title": "Sort sample", "outcome": "done"}),
        (0, 11, {"kind": "turn", "who": "owner", "title": "Denied sample", "refused": True}),
        (0, 13, {"kind": "asleep", "title": "Rest"}),
    ]


def permitted(request, origin):
    return request.method == "GET" and request.url.startswith(origin + "/")


async def screen(origin, key, output, day):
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
                "--ghostco-history-only",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        try:
            context = await browser.new_context(
                viewport={"width": 1440, "height": 940},
                locale="en-US",
                timezone_id="UTC",
                service_workers="block",
            )
            page = await context.new_page()
            page.set_default_timeout(5500)

            async def route_local(route):
                if permitted(route.request, origin):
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
                        "width": int.from_bytes(png[16:20], "big"),
                        "height": int.from_bytes(png[20:24], "big"),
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

            async def open_history():
                await page.locator("button.pg-new.cal").click()
                await page.locator(".pc-create").wait_for()
                await page.locator('[data-act="cal-view"][data-arg="day"]').click()
                await page.locator(f'.pc-col[data-day="{(day + 86400) * 1000}"]').wait_for()
                await previous.click()
                await page.locator(f'.pc-col[data-day="{day * 1000}"]').wait_for()
                await page.locator(".pc-sleep").wait_for()

            previous = page.locator('[data-act="cal-step"][data-arg="-1"]')
            turns = page.locator(".pc-body .pc-ev")
            rest = page.locator(".pc-body .pc-sleep")

            async def snapshot():
                return {
                    "turns": await turns.evaluate_all(
                        """nodes => nodes.map(n => ({
                            title: n.querySelector('b').innerText,
                            start: Number(n.dataset.start),
                            label: n.getAttribute('aria-label'),
                            refused: !!n.querySelector('.oc.refused'),
                            done: !!n.querySelector('.oc.done')
                        })).sort((a,b) => a.start - b.start)"""
                    ),
                    "sleep": await rest.evaluate_all("nodes => nodes.map(n => n.title)"),
                }

            async def toggle(kind):
                await page.locator(f".pc-cals label.{kind} span").click()

            async def center(locator):
                await locator.evaluate("n => n.scrollIntoView({block:'center'})")
                await page.mouse.move(1, 1)

            await open_history()
            full = await snapshot()
            validate(full, day)
            await center(turns.filter(has_text="Denied sample"))
            await capture("01-history", "Two synthetic turns and a sleep interval, UTC")
            await turns.filter(has_text="Denied sample").click()
            details = page.locator(".pc-pop").filter(has_text="the safety layer refused a step")
            await details.wait_for()
            await capture("02-refusal", "Native detail identifies the refused step")
            await page.keyboard.press("Escape")
            await details.wait_for(state="hidden")
            await toggle("own")
            require(await snapshot() == {**full, "turns": full["turns"][1:]}, "autonomous")
            await toggle("owner")
            require(await snapshot() == {**full, "turns": []}, "scheduled")
            await center(rest)
            await capture("03-rest", "Only the sleep band remains after hiding both turn types")
            await toggle("own")
            await toggle("owner")
            await toggle("sleep")
            require(await snapshot() == {**full, "sleep": []}, "sleep filter")
            await toggle("sleep")
            require(await snapshot() == full, "reset filters")
            await previous.click()
            await page.locator(f'.pc-col[data-day="{(day - 86400) * 1000}"]').wait_for()
            await turns.filter(has_text="Earlier sample").wait_for()
            earlier = await snapshot()
            require(
                [t["title"] for t in earlier["turns"]] == ["Earlier sample"]
                and earlier["turns"][0]["start"] == day - 14 * 3600
                and not earlier["sleep"],
                "date filter",
            )
            await center(turns)
            await capture("04-earlier", "Previous day contains only the earlier turn")
            await page.reload(wait_until="domcontentloaded")
            await open_history()
            require(await snapshot() == full, "reload mismatch")
            await center(turns.filter(has_text="Denied sample"))
            await capture(
                "05-reloaded", "Same turns, refusal and sleep after reload and navigation"
            )
            return {
                "frames": frames,
                "history": full,
                "earlier": earlier,
                "filters": ["own", "owner", "sleep"],
                "reload_match": True,
            }
        finally:
            await browser.close()


def validate(full, day):
    from tools.lab_native_host import require

    require(len(full["turns"]) == 2, "turn count")
    done, refused = full["turns"]
    require(
        done["title"] == "Sort sample"
        and done["start"] == day + 9 * 3600
        and done["done"]
        and not done["refused"],
        "completed turn",
    )
    require(
        refused["title"] == "Denied sample"
        and refused["start"] == day + 11 * 3600
        and refused["refused"]
        and "refused by the safety layer" in refused["label"],
        "refused turn",
    )
    require(full["sleep"] == ["Asleep · 13:00–14:00"], "sleep interval")


async def check(api, origin, key, pid, day, output):
    from tools.lab_native_host import require

    require((await api.get("/api/host")).status_code == 401, "authentication")
    api.headers["X-Session-API-Key"] = key
    meta = (await api.get("/api/host")).raise_for_status().json()
    require(meta["pid"] == pid and meta["url"] == origin and meta["idle_limit"] == 120, "host")

    return await screen(origin, key, output, day)


async def exercise(root, output=None):
    import httpx

    from ghostco import native
    from tools.lab_native_host import require

    with tempfile.TemporaryDirectory(prefix="ghost-console-") as base:
        folder = Path(base).resolve()
        day = int(
            (datetime.now(UTC) - timedelta(days=1))
            .replace(hour=0, minute=0, second=0, microsecond=0)
            .timestamp()
        )
        env = native.environment(folder)
        env["PATH"] = env["TEMP"]
        path = folder / "harness" / "host" / "host.json"
        control = Path(native.__file__).with_name("native_console.py")
        proc = await asyncio.create_subprocess_exec(
            *native.command(root, "--host", str(control), str(day), script=Path(__file__)),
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
                    async with asyncio.timeout(18):
                        result = await check(
                            api, state["url"], state["token"], proc.pid, day, output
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

    home = Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]).resolve(strict=True)
    root = checked(home)
    evidence = home.parents[1] / "evidence"
    history = evidence / "history-only"
    if history.resolve() != history or evidence.resolve() != evidence:
        raise ValueError("unexpected evidence destination")
    output = history / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    output.mkdir(parents=True, exist_ok=False)
    result = asyncio.run(exercise(root, output))
    with (output / "manifest.json").open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2)
    print(
        json.dumps(
            {
                "run": output.name,
                "frames": len(result["frames"]),
                "reload_match": result["reload_match"],
                "stopped": result["stopped"],
            }
        )
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--host"]:
        host = runpy.run_path(str(Path(__file__).with_name("lab_native_host.py")))
        raise SystemExit(host["child"](__file__))
    run()
