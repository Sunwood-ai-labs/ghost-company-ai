"""Exercise the native Simulate form with a dormant identity and no execution backend."""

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

EVENTS = (
    {"kind": "owner.message", "place": "main", "addressed": True},
    {"kind": "folder.changed", "place": "repo", "addressed": False},
)


def child(control):
    host = runpy.run_path(str(Path(__file__).with_name("lab_native_host.py")))
    sys.addaudithook(host["guard"])
    from threading import local

    from harness_agent import host as agent_host
    from harness_agent.runtime.life import Identity, Life, Service

    def forbidden(*args, **kwargs):
        Path("attempt").touch()
        raise RuntimeError("execution forbidden")

    def dormant(service, name):
        host["require"](name in ("linden", "maple"), "unexpected identity")
        with service._lock:
            if name not in service.lives:
                service.lives[name] = Life(
                    Identity(name, create=False),
                    model=forbidden,
                    runner_factory=forbidden,
                    model_ready=lambda *_: False,
                )
            return service.lives[name]

    def close(service):
        for life in service.active():
            life.chats.close()

    # Observe the real handler on its request thread, excluding other UI reads.
    probe = local()
    simulate = agent_host._simulate_tree

    def audit(event, args):
        if getattr(probe, "active", False) and (
            (event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            or event in {"os.remove", "os.rename", "socket.connect", "subprocess.Popen"}
        ):
            probe.effects += 1

    def idle(life):
        return (
            not (
                life.alive or life.busy or life.current or life._queued or any(life.queues.values())
            )
            and life.inbox.empty()
        )

    def observe(life, body):
        host["require"](idle(life), "busy before simulation")
        probe.effects = 0
        probe.active = True
        try:
            result = simulate(life, body)
        finally:
            probe.active = False
        host["require"](idle(life), "busy after simulation")
        with Path("observations").open("a", encoding="utf8") as stream:
            print(
                json.dumps({"event": body["event"]["kind"], "effects": probe.effects}), file=stream
            )
        return result

    sys.addaudithook(audit)
    agent_host._simulate_tree = observe
    Life.start = Life.wake = forbidden
    Service.start = lambda self: None
    Service.life = dormant
    Service.close = close
    return host["child"](control)


def permitted(request, origin):
    if not request.url.startswith(origin + "/"):
        return False
    if request.method == "GET":
        return True
    if request.method != "POST" or request.url != origin + "/api/agent/tree":
        return False
    return any(
        request.post_data_json
        == {"identity": "linden", "action": "simulate", "event": event, "facts": None}
        for event in EVENTS
    )


async def screen(origin, key, output):
    from playwright.async_api import async_playwright

    from tools.lab_native_host import require

    frames = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="chrome",
            headless=True,
            args=[
                "--disable-background-networking",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ],
        )
        try:
            context = await browser.new_context(
                viewport={"width": 1536, "height": 960}, locale="en-US", service_workers="block"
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

            async def capture(name, caption):
                if output is None:
                    return
                body = await page.locator("body").inner_text()
                for private in (key, "token=", "USERPROFILE", "Users\\"):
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
                        "content": caption,
                        "synthetic": True,
                        "sha256": hashlib.sha256(png).hexdigest(),
                        "width": 1536,
                        "height": 960,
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

            await page.locator("button.pg-new[data-act=customizations]").click()
            await page.locator('button[data-cu-tab="tree"]:visible').click()
            await page.locator("[data-bt-sim-toggle]").click()
            form = page.locator("[data-bt-sim-form]")
            strip = form.locator("[data-bt-sim-result]")
            cases = []
            for event in EVENTS:
                if event["kind"] == "folder.changed":
                    await form.locator("[data-bt-sim-preset]").click()
                    await page.get_by_text("folder.changed", exact=True).first.click()
                await form.locator("[name=sim_event]").fill(event["kind"])
                await form.locator("[name=sim_place]").fill(event["place"])
                await form.locator("[name=sim_addressed]").set_checked(event["addressed"])
                async with page.expect_response(
                    lambda r: r.request.method == "POST" and r.url == origin + "/api/agent/tree"
                ) as pending:
                    await form.locator("[name=sim_run]").click()
                reply = await pending.value
                require(reply.ok and reply.request.post_data_json["event"] == event, "event")
                result = await reply.json()
                badge = "LLM" if result["wakes_llm"] else "0-LLM"
                await strip.get_by_text(badge, exact=True).wait_for()
                paths = await strip.locator(".bt-sim-paths button").all_inner_texts()
                require(paths == [" › ".join(p) for p in result["lit_paths"]], "paths")
                primary = result["primary"]
                if primary:
                    await strip.get_by_text(primary["name"], exact=True).wait_for()
                if event["kind"] == "owner.message":
                    require(
                        primary
                        and primary["name"] == "owner_message"
                        and primary["path"] in result["lit_paths"]
                        and result["wakes_llm"],
                        "owner route",
                    )
                selection = await page.locator("[data-bt-detail] [data-bt-edit]").evaluate_all(
                    "rows => rows.map(node => node.dataset.btEdit)"
                )
                cases.append(
                    {
                        "event": event,
                        "inspected_nodes": selection,
                        "predicted": badge,
                        "paths": paths,
                        "primary": primary and primary["name"],
                    }
                )
                await capture(event["kind"], f"Simulate {event['kind']} predicts {badge}: {paths}")
                await strip.locator("[data-bt-sim-clear]").click()
                await strip.locator(".bt-sim-badge").wait_for(state="hidden")
            return {"cases": cases, "frames": frames}
        finally:
            await browser.close()


async def check(api, origin, key, pid, folder, output):
    from tools.lab_native_host import require

    require((await api.get("/api/host")).status_code == 401, "authentication")
    api.headers["X-Session-API-Key"] = key
    meta = (await api.get("/api/host")).raise_for_status().json()
    require(meta["pid"] == pid and meta["url"] == origin, "host")
    result = await screen(origin, key, output)
    require(not (folder / "attempt").exists(), "execution attempted")
    observed = [
        json.loads(line)
        for line in (folder / "observations").read_text(encoding="utf8").splitlines()
    ]
    require(
        observed == [{"event": event["kind"], "effects": 0} for event in EVENTS],
        f"unexpected simulation effects: {observed}",
    )
    return {
        **result,
        "execution_attempted": False,
        "idle_before_and_after": True,
        "handler_audit": observed,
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
