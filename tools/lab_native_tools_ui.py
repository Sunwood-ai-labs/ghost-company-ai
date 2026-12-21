"""Verify native access settings with two inert, on-demand MCP records."""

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

ACCESS = "/api/agent/access"
ITEM = {"domain": "mcp", "name": "garden"}
BOTS = ["linden", "maple"]


def child(control):
    host = runpy.run_path(str(Path(__file__).with_name("lab_native_host.py")))
    sys.addaudithook(host["guard"])
    from harness.host.server import HostServer
    from harness.settings import Settings

    original = HostServer.start_background

    def start(server):
        Settings(Path.cwd() / "harness").put(
            "connectors",
            [
                {
                    "id": name,
                    "transport": "stdio",
                    "command": "absent-" + name,
                    "on_demand": True,
                    "enabled": True,
                }
                for name in ("garden", "pond")
            ],
        )
        original(server)

    HostServer.start_background = start
    return host["child"](control)


def permitted(request, origin, expected):
    if not request.url.startswith(origin + "/"):
        return False
    if request.method == "GET":
        return True
    return (
        expected is not None
        and request.method == "POST"
        and request.url == origin + ACCESS
        and request.post_data_json == expected
    )


async def check(api, origin, key, pid, folder, output):
    from playwright.async_api import async_playwright, expect

    from tools.lab_native_host import require

    require((await api.get("/api/host")).status_code == 401, "authentication")
    api.headers["X-Session-API-Key"] = key
    meta = (await api.get("/api/host")).raise_for_status().json()
    require(meta["pid"] == pid and meta["url"] == origin, "host")
    frames = []
    stages = []
    expected = None
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="chrome",
            headless=True,
            timeout=8000,
            args=[
                "--disable-background-networking",
                "--no-proxy-server",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        try:
            context = await browser.new_context(
                viewport={"width": 1366, "height": 820}, locale="en-US", service_workers="block"
            )
            page = await context.new_page()
            page.set_default_timeout(3500)

            async def route_local(route):
                if permitted(route.request, origin, expected):
                    await route.continue_()
                else:
                    await route.abort()

            await context.route("**/*", route_local)
            await context.route_web_socket("**/*", lambda ws: ws.close())

            async def capture(name, description):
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
                        "browser": "Chrome " + browser.version,
                        "stage": name,
                        "synthetic": True,
                        "description": description,
                        "sha256": hashlib.sha256(png).hexdigest(),
                        "width": 1366,
                        "height": 820,
                    }
                )

            async def save(button, **data):
                nonlocal expected
                expected = data
                async with page.expect_response(
                    lambda r: r.request.method == "POST" and r.url == origin + ACCESS
                ) as saved:
                    await button.click()
                expected = None
                require((await saved.value).ok, "access save")

            async def verify(mode, users):
                snap = (await api.get(ACCESS)).raise_for_status().json()
                policies = {row["id"]: row["access"] for row in snap["identities"]}
                require(sorted(policies) == BOTS, "unexpected identities")
                for bot in BOTS:
                    selected = bot == "linden" and mode == "selected"
                    policy = policies[bot]
                    require(policy["mode"] == (mode if bot == "linden" else "all"), "mode")
                    allow = (["garden"] if bot in users else []) + ["pond"] if selected else []
                    deny = [] if selected or bot in users else ["garden"]
                    require(policy["mcp"] == {"allow": allow, "deny": deny}, "policy " + bot)
                stages.append({"mode": mode, "garden": users, "pond": BOTS})

            async def home(first=False):
                async with page.expect_response(
                    lambda r: r.url.split("?")[0] == origin + "/api/app/found"
                ) as fresh:
                    if first:
                        await page.goto(origin + "/?token=" + key, wait_until="domcontentloaded")
                    else:
                        await page.reload(wait_until="domcontentloaded")
                if (await (await fresh.value).json()).get("needed"):
                    await page.locator("button[data-later]").click()
                await (
                    page.locator("button.pg-me:visible")
                    .get_by_text("Linden", exact=True)
                    .first.wait_for()
                )

            mode = page.locator("[data-acc-mode]")
            garden = page.locator('[data-acc-item="mcp"][data-name="garden"]')
            pond = page.locator('[data-acc-item="mcp"][data-name="pond"]')
            pill = page.locator('[data-bot-access="mcp"][data-item="garden"]')

            async def access(selected, enabled):
                await page.locator(".pg-foot .set").click()
                await page.locator('[data-act="settings"][data-arg="access"]').click()
                await expect(mode).to_contain_text(
                    "Selected only" if selected else "Inherit global"
                )
                await expect(garden).to_have_attribute("aria-checked", str(enabled).lower())
                await expect(pond).to_have_attribute("aria-checked", "true")

            async def menu(label):
                await home()
                await page.locator('.pg-new[data-act="customizations"]').click()
                await page.locator('[data-cu-tab="connectors"]').click()
                await expect(pill).to_have_text(label)
                await pill.click()

            await home(True)
            await access(False, True)
            await verify("all", BOTS)
            await capture("01-all", "Linden inherits both MCP entries")
            await save(garden, identity="linden", action="set_item", allowed=False, **ITEM)
            await home()
            await access(False, False)
            await verify("all", ["maple"])
            await capture("02-excluded", "Linden excludes garden and retains pond")
            await mode.click()
            await save(
                page.get_by_text("Selected only", exact=True).last,
                identity="linden",
                action="set_mode",
                mode="selected",
            )
            await home()
            await access(True, False)
            await verify("selected", ["maple"])
            await capture("03-selected", "Only pond is selected for Linden")
            await menu("Maple")

            def option(label):
                return page.get_by_role("menuitemradio", name=label)

            await save(option("None"), action="set_item_bots", bots=[], **ITEM)
            await verify("selected", [])
            await menu("None")
            await save(option("Linden"), action="set_item", identity="linden", allowed=True, **ITEM)
            await menu("Linden")
            await expect(option("Linden")).to_have_attribute("aria-checked", "true")
            await expect(option("Maple")).to_have_attribute("aria-checked", "false")
            await verify("selected", ["linden"])
            await capture("04-garden", "Garden grants access only to Linden after reload")
            await home()
            await access(True, True)
            await capture("05-return", "Linden now has both selected entries")
            return {"stages": stages, "frames": frames}
        finally:
            await browser.close()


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
                    async with asyncio.timeout(20):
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
        output.mkdir(parents=True, exist_ok=False)
    result = asyncio.run(exercise(root, output))
    if output:
        with (output / "manifest.json").open("x", encoding="utf8") as stream:
            json.dump(result, stream, indent=2)
    print(json.dumps(result))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--host"]:
        raise SystemExit(child(sys.argv[2]))
    run()
