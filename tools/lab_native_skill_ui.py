"""Inspect two comment-only revisions and delete a disposable native skill in Chrome."""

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

LEARNED = "/api/agent/learned"
NAME = "packing"
OLD = "Pack by size."
NEW = "Pack by color."
DOC = f"---\nname: {NAME}\ndescription: Packing guide\n---\n{NEW}\n"


def main(action, idle):
    """Called only after lab_native_host.child checks isolation and installs its guard."""
    from unittest.mock import patch

    from harness.sdk import Revision, candidate
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life, Service

    def forbidden(*args, **kwargs):
        Path("attempt").touch()
        raise RuntimeError("Life startup forbidden")

    with patch.object(Life, "start", forbidden):
        residents = {name: Life(Identity(name, create=False)) for name in ("linden", "maple")}
        try:
            learning = residents["linden"].learning
            Path("SKILL.md").write_text(DOC, encoding="utf8")
            learning.install("SKILL.md")
            # Diff reads the learner's source history, not the installed markdown.
            texts = (OLD, NEW) if sys.argv[3] == "history" else (NEW,)
            for text in texts:
                entry = candidate(
                    "skill", NAME, "# " + text, summary="Packing guide", origin="hand"
                )
                if not learning.learner().admit(entry, "proposed")["admitted"]:
                    raise RuntimeError("revision rejected")
            db = learning.learner()
            revisions = [row["revision"] for row in db.index()[entry.key]["history"]]
            sources = [Revision.read(db.directory, rev).source.decode() for rev in revisions]
            if sources != ["# " + text + "\n" for text in texts]:
                raise RuntimeError("unexpected revision contents")
            history = {"revisions": revisions, "sources": sources}
            try:
                learning.diff(NAME)
            except TypeError as exc:
                if "lines to compare must be str" not in str(exc) or "bytes" not in str(exc):
                    raise
                history["sdk_diff_error"] = "TypeError: bytes passed to text diff"
            undo = learning.undo

            def verify_undo(name):
                result = undo(name)
                stored = (db.directory / entry.key).read_bytes()
                if stored != sources[0].encode("utf8"):
                    raise RuntimeError("previous revision was not restored")
                return result

            learning.undo = verify_undo
            print(json.dumps(history), flush=True)
            with patch.object(Service, "life", lambda self, name: residents[name]):
                status = runpy.run_path(sys.argv[2])["main"](action, idle)
            if any(life.alive for life in residents.values()):
                raise RuntimeError("unexpected running Life")
            return status
        finally:
            for life in residents.values():
                life.chats.close()


def permitted(request, origin, expected):
    if not request.url.startswith(origin + "/"):
        return False
    if request.method == "GET":
        return True
    return (
        expected in ("diff", "delete", "undo")
        and request.method == "POST"
        and request.url == origin + LEARNED
        and request.post_data_json == {"identity": "linden", "action": expected, "name": NAME}
    )


async def check(api, origin, key, pid, history, output):
    from playwright.async_api import async_playwright, expect

    from tools.lab_native_host import require

    require((await api.get("/api/host")).status_code == 401, "authentication")
    api.headers["X-Session-API-Key"] = key
    meta = (await api.get("/api/host")).raise_for_status().json()
    require(meta["pid"] == pid and meta["url"] == origin, "host")
    frames = []
    expected = None
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="chrome",
            headless=True,
            timeout=8000,
            args=[
                "--disable-background-networking",
                "--no-proxy-server",
                "--ghostco-skill-only",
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
                png = await page.screenshot(
                    animations="allow" if name == "02-error" else "disabled"
                )
                filename = name + ".png"
                with (output / filename).open("xb") as stream:
                    stream.write(png)
                frames.append(
                    {
                        "file": f"{output.name}/{filename}",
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

                await page.locator('.pg-new[data-act="customizations"]').click()
                await page.locator("[data-sk-list]").wait_for()

            async def catalog():
                response = await api.get(LEARNED, params={"identity": "linden"})
                return response.raise_for_status().json()["skills"]

            async def submit(button, action):
                nonlocal expected
                expected = action
                async with page.expect_response(
                    lambda r: r.request.method == "POST" and r.url == origin + LEARNED
                ) as saved:
                    await button.click()
                expected = None
                response = await saved.value
                require(response.ok, f"{action} failed with HTTP {response.status}")
                return (await response.json())["result"]

            await home(True)
            item = page.locator(f'[data-sk-sel="{NAME}"]')
            await item.click()
            detail = page.locator("[data-sk-detail]")
            await expect(detail.locator("h3")).to_have_text(NAME)
            await expect(detail.locator("code")).to_have_text(DOC)
            rows = await catalog()
            require(len(rows) == 1 and rows[0]["name"] == NAME and rows[0]["uses"] == 0, "skill")
            files = await api.get("/api/app/skill", params={"identity": "linden", "name": NAME})
            require(
                files.raise_for_status().json()["files"] == [{"name": "SKILL.md", "text": DOC}],
                "doc",
            )
            await capture("01-skill", "Packing guide instructions and zero uses")
            diff = await submit(detail.locator('[data-sk-act="diff"]'), "diff")
            require([row["revision"] for row in diff["history"]] == history["revisions"], "history")
            restored = None
            if len(history["revisions"]) == 2:
                await expect(page.locator(".logtail .del")).to_have_text("-# " + OLD)
            await expect(page.locator(".logtail .add")).to_have_text("+# " + NEW)
            await capture("02-diff", "Read the previous and current skill sources")
            await page.locator("[data-default][data-dismiss]:visible").click()
            if len(history["revisions"]) == 2:
                undo = await submit(detail.locator('[data-sk-act="undo"]'), "undo")
                restored = undo.get("to")
                require(undo.get("undone") == NAME and restored == history["revisions"][0], "undo")
                await home()
                await item.click()
                check = await submit(detail.locator('[data-sk-act="diff"]'), "diff")
                require("+# " + NEW not in check["diff"], "new version survived undo")
                # The active source now equals the previous revision.
                require(
                    not check["diff"] or "+# " + OLD in check["diff"], "missing previous source"
                )
                await page.locator("[data-default][data-dismiss]:visible").wait_for()
                await capture(
                    "02-undo", "Reloaded comparison after restoring the previous revision"
                )
                await page.locator("[data-default][data-dismiss]:visible").click()
            await detail.locator('[data-sk-act="delete"]').click()
            await page.get_by_text(f"Delete skill {NAME}?", exact=True).wait_for()
            await capture("03-confirm", "Review deletion of the disposable packing skill")
            removed = await submit(page.locator("[data-yes][data-default]:visible"), "delete")
            require(removed == {"deleted": NAME}, "delete response")
            empty = page.locator("[data-sk-list]").get_by_text("No skills yet", exact=True)
            await empty.wait_for()
            await home()
            await empty.wait_for()
            await expect(item).to_have_count(0)
            await expect(detail.locator("code")).to_have_count(0)
            after = await catalog()
            require(after == [], "persisted deletion")
            await capture("04-reload", "Empty skill library after reload")
            return {
                "skill": NAME,
                "text": NEW,
                "uses": rows[0]["uses"],
                **history,
                "diff": diff.get("diff"),
                "restored": restored,
                "deleted": removed["deleted"],
                "after_reload": after,
                "frames": frames,
            }
        finally:
            await browser.close()


async def exercise(root, output=None):
    results = {}
    for mode in ("initial", "history"):
        dest = output / mode if output else None
        if dest:
            dest.mkdir()
        results[mode] = await scenario(root, mode, dest)
    return results


async def scenario(root, mode, output):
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
            *native.command(root, "--host", str(control), mode, script=Path(__file__)),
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
            history = json.loads(head)
            announce = json.loads(await asyncio.wait_for(proc.stdout.readline(), timeout=10))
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
                            api, state["url"], state["token"], proc.pid, history, output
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
        host = runpy.run_path(str(Path(__file__).with_name("lab_native_host.py")))
        raise SystemExit(host["child"](__file__))
    run()
