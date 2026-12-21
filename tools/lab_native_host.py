"""Exercise the optional Ghost console with a disposable operator and no external clients."""

from __future__ import annotations

import asyncio
import json
import os
import runpy
import sys
import tempfile
from pathlib import Path


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def guard(event, args):
    if event.startswith(("subprocess.", "os.exec", "os.spawn", "os.system", "os.startfile")):
        raise FileNotFoundError("not present in this lab")
    if event in {"socket.connect", "socket.bind"}:
        address = args[1]
        if not isinstance(address, tuple) or address[0] != "127.0.0.1":
            raise OSError("lab only")
    if event == "socket.getaddrinfo" and args[0] not in ("127.0.0.1", None):
        raise OSError("lab only")


def child(control):
    """Use actual UI and background service code, with synthetic identities and a blank PATH."""
    home = Path.cwd()
    require(
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and home.name.startswith("ghost-console-")
        and Path(os.environ["HARNESS_DATA"]) == home / "harness"
        and Path(os.environ["HOME"]) == home,
        "dedicated data required",
    )
    sys.addaudithook(guard)
    from harness import model_list, onboarding
    from harness.host import Host
    from harness_agent.memory import state

    require(Host.connect(start=False) is None, "pre-existing service")
    state.create("linden", display="Linden", settings={"agent.proactive": "off"})
    state.create("maple", display="Maple", settings={"agent.proactive": "off"})
    state.use("linden")
    root = home / "harness"
    (root / "models.json").write_text("[]", encoding="utf8")
    for ident in ("alpha-local", "beta-local"):
        model_list.models(root, {"action": "save", "provider": "acp:fixture", "model": ident})

    def forbidden(*args, **kwargs):
        (home / "attempt").touch()
        raise RuntimeError("attempted to install an agent")

    onboarding.prepare_agent = forbidden
    return runpy.run_path(control)["main"]("serve", 120)


async def check(api, origin, key, pid, folder, output):
    require((await api.get("/api/host")).status_code == 401, "authentication")
    api.headers["X-Session-API-Key"] = key
    meta = (await api.get("/api/host")).raise_for_status().json()
    require(
        meta["pid"] == pid and meta["idle_limit"] == 120 and meta["url"] == origin, "wrong host"
    )
    old = (await api.get("/api/ghost/identities")).raise_for_status().json()
    new = (await api.get("/api/agent/identities")).raise_for_status().json()

    def stable(rows):
        return sorted(
            ({k: v for k, v in x.items() if k != "last_active"} for x in rows),
            key=lambda x: x["id"],
        )

    require(
        stable(old) == stable(new) and sorted(x["id"] for x in new) == ["linden", "maple"],
        "identity aliases",
    )
    require([x["id"] for x in new if x["current"]] == ["linden"], "selection")
    for method in ("GET", "POST"):
        params = {"provider": "acp:codex", "refresh": "true"}
        call = {"params": params} if method == "GET" else {"json": params}
        resp = await api.request(method, "/api/app/models/catalog", **call)
        require(
            resp.status_code == 200
            and resp.json()["models"] == []
            and not (folder / "attempt").exists(),
            "unexpected catalog operation",
        )
    resp = await api.post(
        "/api/agent/identity", json={"action": "rename", "id": "maple", "name": "Maple Studio"}
    )
    resp.raise_for_status()
    saved = (await api.get("/api/ghost/identities")).raise_for_status().json()
    require(
        any(x["name"] == "Maple Studio" and x["id"] == "maple" and not x["current"] for x in saved),
        "read back",
    )
    result = {
        "host": True,
        "unauthenticated": 401,
        "identities": len(new),
        "catalog_lookups": 2,
        "installs": 0,
    }
    if output:
        result["tabs"], expected = await screen(origin, key, output)
        stored = (await api.get("/api/agent/identities")).raise_for_status().json()
        selected = {x["id"]: x for x in stored}
        require(
            selected["linden"]["current"] and not selected["maple"]["current"],
            "wrong active identity",
        )
        require(
            selected["maple"]["model"] == expected
            and selected["maple"]["model"] != selected["linden"]["model"],
            "model not isolated",
        )
        result["profile_saved"] = True
    return result


async def screen(origin, key, output):
    from playwright.async_api import TimeoutError as BrowserTimeout
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        b = await pw.chromium.launch(
            channel=os.environ.get("GHOSTCO_BROWSER_CHANNEL") or None, headless=True
        )
        try:
            p = await b.new_page(
                viewport={"width": 1366, "height": 820}, locale="en-US", service_workers="block"
            )
            p.set_default_timeout(7500)

            async def local(route):
                if route.request.url.startswith(origin + "/"):
                    await route.continue_()
                else:
                    await route.abort()

            await p.route("**/*", local)
            async with p.expect_response(
                lambda r: r.url.split("?")[0] == origin + "/api/app/found"
            ) as fresh:
                res = await p.goto(origin + "/?token=" + key, wait_until="domcontentloaded")
            found = await (await fresh.value).json()
            require(res.status == 200, "page")
            if found.get("needed"):
                await p.locator("button[data-later]").click()
            me = p.locator("button.pg-me:visible")
            await me.get_by_text("Linden", exact=True).first.wait_for()
            await me.click()
            await p.get_by_text("Maple Studio", exact=True).first.wait_for()

            async def capture(label):
                text = await p.locator("body").inner_text()
                require(key not in text and "token=" not in text, "secret in console")
                target = output / ("native-" + label + ".png")
                require(not target.exists(), "capture already exists")
                await p.screenshot(path=str(target), animations="disabled")

            await capture("identities")
            await p.get_by_text("Edit Ghost Bot & persona", exact=False).first.click()
            picker = p.locator("button.id-pick[data-act=settings-picker]:visible")
            await picker.click()
            await p.get_by_text("Maple Studio", exact=True).last.click()
            await picker.get_by_text("Maple Studio", exact=True).wait_for()
            button = p.locator("button[data-own-model]:visible")
            await button.click()
            await p.locator(".model-menu:visible").get_by_text("Beta Local", exact=True).click()
            await p.wait_for_function(
                """()=>document.querySelector('[data-own-model]')?.dataset.value"""
            )
            await button.get_by_text("Beta Local", exact=False).first.wait_for()
            selected_id = await button.get_attribute("data-value")
            require(bool(selected_id), "profile choice")
            await capture("profile")
            await p.locator("button[data-act=settings-close]:visible").click()
            await p.reload(wait_until="domcontentloaded")
            await me.get_by_text("Linden", exact=True).first.wait_for()
            await me.click()
            await p.get_by_text("Edit Ghost Bot & persona", exact=False).first.click()
            await picker.click()
            await p.get_by_text("Maple Studio", exact=True).last.click()
            await picker.get_by_text("Maple Studio", exact=True).wait_for()
            await button.get_by_text("Beta Local", exact=False).first.wait_for()
            require(await button.get_attribute("data-value") == selected_id, "profile persisted")
            await p.locator("button[data-act=settings-close]:visible").click()
            await p.locator("button.pg-new[data-act=customizations]").click()
            for tab, child in [
                ("skills", ".cu-split"),
                ("rules", ".cu-split"),
                ("memory", ".cu-split"),
                ("connectors", ".cu-page"),
                ("packages", ".cu-page"),
                ("tree", ".bt-shell"),
            ]:
                choice = p.locator(f'button[data-cu-tab="{tab}"]:visible')
                await choice.click()
                await p.locator(f'[data-cu-tab="{tab}"][aria-selected=true]').wait_for()
                body = p.locator(".pg-custom .cu-body " + child).first
                await body.wait_for()
                require(len(await body.inner_text()) >= 5, "empty " + tab)
                require(
                    await me.get_by_text("Linden", exact=True).first.is_visible(),
                    "current identity changed",
                )
                if tab in {"tree", "memory"}:
                    await capture(tab)
            return 6, selected_id
        except BrowserTimeout:
            if (
                key not in await p.locator("body").inner_text()
                and not (output / "diagnosis.png").exists()
            ):
                await p.screenshot(path=output / "diagnosis.png", animations="disabled")
            raise
        finally:
            await b.close()


async def exercise(root, output=None):
    import httpx

    from ghostco import native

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
    from ghostco.config import home_dir
    from ghostco.native import checked

    saved = os.environ.get("GHOSTCO_SCREEN_DIR")
    print(
        json.dumps(
            asyncio.run(exercise(checked(home_dir(create=False)), Path(saved) if saved else None))
        )
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--host"]:
        raise SystemExit(child(sys.argv[2]))
    run()
