"""Exercise the native per-chat composer picker in disposable offline Chrome."""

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

A = "Orchard notes"
B = "River notes"
CHATS = "/api/agent/chats"


def child(control):
    host = runpy.run_path(str(Path(__file__).with_name("lab_native_host.py")))
    sys.addaudithook(host["guard"])
    from harness import model_list
    from harness.host.server import HostServer

    original = HostServer.start_background

    def start(server):
        original(server)
        chats = server.background["agent"].life("linden").chats
        entries = model_list.models(Path.cwd() / "harness")
        alpha = next(m["id"] for m in entries if m["model"] == "alpha-local")
        for title in (A, B):
            chat = chats.new(title)
            chats.update(chat, model=alpha)
            chats.record(chat, "reply", text=f"{title} are ready.")

    HostServer.start_background = start
    return host["child"](control)


def permitted(request, origin, ids, beta):
    if not request.url.startswith(origin + "/"):
        return False
    path = request.url.split("?", 1)[0][len(origin) :]
    if request.method == "GET":
        return path != "/api/app/models/catalog"
    if request.method != "POST" or path not in (CHATS, "/api/agent/opened"):
        return False
    data = request.post_data_json
    if path == "/api/agent/opened":
        return any(data == {"identity": "linden", "chat": chat} for chat in ids.values())
    return data == {
        "identity": "linden",
        "action": "model",
        "chat": ids[A],
        "model": beta,
        "effort": None,
        "model_options": None,
    }


async def screen(origin, key, ids, beta, readback, output):
    from playwright.async_api import async_playwright

    from tools.lab_native_host import require

    frames = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="chrome",
            timeout=10000,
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
                if permitted(route.request, origin, ids, beta):
                    await route.continue_()
                else:
                    await route.abort()

            await context.route("**/*", route_local)
            await context.route_web_socket("**/*", lambda ws: ws.close())

            async def capture(name, purpose):
                await page.get_by_text(
                    "Cannot reach the local service", exact=False
                ).first.wait_for(state="hidden")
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
                        "purpose": purpose,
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

            picker = page.locator("button.pick.model[data-act=model-pick]:visible")

            async def inspect(title, expected, stage):
                button = page.locator(f'button.pg-chat[data-arg="{ids[title]}"]:visible')
                await button.click()
                await page.locator(
                    f'button.pg-chat[data-arg="{ids[title]}"][aria-current="page"]:visible'
                ).wait_for()
                await page.get_by_text(f"{title} are ready.", exact=True).first.wait_for()
                await picker.filter(has_text=expected).wait_for()
                await capture(stage, f"{title} composer shows {expected}")

            await inspect(B, "Alpha Local", "01-b-before")
            await inspect(A, "Alpha Local", "02-a-before")
            await picker.click()
            submenu = page.locator('[data-mo-sub="model"]:visible')
            if await submenu.count():
                await submenu.click()
            option = page.get_by_text("Beta Local", exact=True).last
            await option.wait_for()
            await capture("03-picker", "Both synthetic choices in the composer")
            await option.click()
            confirm = page.get_by_role("button", name="Switch anyway", exact=True)
            await confirm.wait_for()
            await capture("04-confirm", "Existing chat requires confirmation")
            async with page.expect_response(
                lambda r: r.request.method == "POST" and r.url == origin + CHATS
            ) as saved:
                await confirm.click()
            require((await saved.value).ok, "save")
            await picker.filter(has_text="Beta Local").wait_for()
            await readback("saved")
            await page.reload(wait_until="domcontentloaded")
            await inspect(A, "Beta Local", "05-a-reloaded")
            await inspect(B, "Alpha Local", "06-b-unchanged")
            await readback("reloaded")
            return frames
        finally:
            await browser.close()


async def check(api, origin, key, pid, folder, output):
    from tools.lab_native_host import require

    require((await api.get("/api/host")).status_code == 401, "authentication")
    api.headers["X-Session-API-Key"] = key
    meta = (await api.get("/api/host")).raise_for_status().json()
    require(meta["pid"] == pid and meta["url"] == origin and meta["idle_limit"] == 120, "host")

    models = (await api.get("/api/app/models")).raise_for_status().json()["models"]
    names = {m["id"]: m["model"] for m in models}
    require(len(models) == 2 and set(names.values()) == {"alpha-local", "beta-local"}, "models")
    beta = next(k for k, v in names.items() if v == "beta-local")
    ids = {}
    snapshots = {}

    async def readback(stage):
        response = await api.get(CHATS, params={"identity": "linden"})
        rows = response.raise_for_status().json()["chats"]
        selected = [r for r in rows if r["title"] in (A, B)]
        current = {r["title"]: r["chat"] for r in selected}
        require(len(selected) == len(set(current.values())) == 2, "missing chats")
        if not ids:
            ids.update(current)
        require(ids == current, "changed chat IDs")
        values = {r["title"]: names[r["model"]] for r in selected}
        require(values[B] == "alpha-local", "B changed")
        require(values[A] == ("alpha-local" if stage == "before" else "beta-local"), "A")
        snapshots[stage] = values

    await readback("before")
    frames = await screen(origin, key, ids, beta, readback, output)
    return {"api": snapshots, "unauthenticated": 401, "frames": frames}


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
        allowed = root.parents[3] / "evidence" / "picker-isolated"
        if output.resolve().parent != allowed.resolve():
            raise ValueError("dedicated picker evidence subfolder required")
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
