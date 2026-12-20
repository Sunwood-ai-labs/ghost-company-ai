"""Five independent scripted user journeys on newly provisioned Mattermost instances."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
import traceback
from pathlib import Path
from unittest.mock import patch

from playwright.async_api import async_playwright

from ghostco.host import IMAGE
from tools import (
    journey_access,
    journey_ceo,
    journey_lead,
    journey_newcomer,
    journey_ops,
    journey_revoke,
)
from tools.acceptance import require
from tools.journey_ui import enter_site, observed, walkthrough
from tools.lab_mattermost import docker, lab
from tools.lab_office_screen import _diagram_sample, _prepare_user, lab_chrome, lab_session
from tools.lab_speakers import provision

TRACKS = ("newcomer", "ops", "access", "ceo", "lead", "revoke")


async def magnified(pw, root):
    """A disposable extension applies true tab zoom on this test profile only."""
    extension = root / "zoom"
    extension.mkdir()
    (extension / "manifest.json").write_text(
        json.dumps(
            {
                "manifest_version": 3,
                "name": "Lab zoom",
                "version": "1.0",
                "background": {"service_worker": "worker.js"},
            }
        )
    )
    (extension / "worker.js").write_text("chrome.runtime.onInstalled.addListener(() => {});")
    return await pw.chromium.launch_persistent_context(
        root / "profile",
        channel="chromium",
        headless=True,
        viewport={"width": 1280, "height": 800},
        device_scale_factor=1,
        locale="ja-JP",
        forced_colors="active",
        contrast="more",
        timeout=15000,
        args=[
            f"--disable-extensions-except={extension}",
            f"--load-extension={extension}",
            "--disable-background-networking",
            "--disable-quic",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            "--proxy-server=http://127.0.0.1:1",
            "--proxy-bypass-list=127.0.0.1",
        ],
    )


async def zoom(context, page):
    worker = (
        context.service_workers[0]
        if context.service_workers
        else await context.wait_for_event("serviceworker", timeout=5000)
    )
    level = await worker.evaluate("""async () => {
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        await chrome.tabs.setZoom(tab.id, 2);
        return chrome.tabs.getZoom(tab.id);
    }""")
    require(level == 2)
    await page.wait_for_function(
        "innerWidth===640 && innerHeight===400 && devicePixelRatio===2 && matchMedia('(forced-colors: active)').matches",
        timeout=4500,
    )


async def room(mm, slug):
    team = (await mm.api(f"/channels/{mm.public}"))["team_id"]
    channel = await mm.api(
        "/channels", {"team_id": team, "name": slug, "display_name": "Planning", "type": "P"}
    )
    require(channel["type"] == "P" and channel["name"] == slug)
    for member in (mm.bot, mm.third):
        await mm.api(f"/channels/{channel['id']}/members", {"user_id": member})
    return mm.site + "/labteam/channels/" + slug


async def english(mm, name, output):
    guest = name == "newcomer"
    uid, token = (mm.third, mm.other) if guest else (mm.owner, mm.admin)
    await _prepare_user(mm, uid, token)
    user = await mm.api(f"/users/{uid}/patch", {"locale": "en"}, method="PUT", token=token)
    require(user["locale"] == "en")
    first = mm.site + "/labteam/channels/lab-office"
    other = None if guest else await room(mm, "planning")
    async with async_playwright() as pw:
        browser = await lab_chrome(pw)
        try:
            width, height = (820, 1180) if guest else (1366, 768)
            context = await browser.new_context(
                viewport={"width": width, "height": height},
                device_scale_factor=2 if guest else 1,
                has_touch=guest,
                locale="en-US",
                timezone_id="Asia/Tokyo",
                service_workers="block",
            )
            await lab_session(mm, context, guest=guest)
            page = await context.new_page()
            try:
                if guest:
                    await journey_newcomer.exercise(mm, page, first, output)
                else:
                    await journey_ops.exercise(mm, page, first, other, output)
            except Exception:
                await observed(page, mm, output, name + "-blocked")
                raise
        finally:
            await browser.close()


async def access(mm, folder, output):
    await _prepare_user(mm, mm.owner, mm.admin)
    target = await _diagram_sample(mm)
    await mm.post("構文確認\n\n```mermaid\nnotADiagram\n```", channel=mm.group, token=mm.other)
    async with async_playwright() as pw:
        context = await magnified(pw, folder)
        try:
            await lab_session(mm, context)
            page = context.pages[0]
            page.set_default_timeout(6000)
            await page.goto(
                f"{mm.site}/labteam/pl/{target}", wait_until="domcontentloaded", timeout=18000
            )
            await enter_site(page, page.locator(".gc-rich").filter(has_text="リリースの確認"))
            await walkthrough(page)
            await zoom(context, page)
            await page.evaluate("document.fonts.ready.then(()=>true)")
            await observed(page, mm, output, "access-start")
            await journey_access.exercise(mm, page, page.url, output)
        except Exception:
            await observed(page, mm, output, "access-blocked")
            raise
        finally:
            await context.close()


async def run(name, folder, output):
    print(f"START journey {name}", flush=True)
    async with lab() as mm, asyncio.timeout(280):
        if name == "revoke":
            return await journey_revoke.exercise(mm, folder, output)
        office, speakers, tokens = await provision(mm)
        if name in ("newcomer", "ops"):
            return await english(mm, name, output)
        if name == "access":
            return await access(mm, folder, output)
        await _prepare_user(mm, mm.owner, mm.admin)
        with patch.dict(os.environ, tokens):
            action = {"ceo": journey_ceo.exercise, "lead": journey_lead.exercise}[name]
            await action(mm, folder, office, speakers, output)


def details(exc):
    # Location only. Browser tracebacks and remote error messages can include post content.
    causes = []
    for _ in range(5):
        if exc is None:
            break
        trace = [
            Path(x.filename).stem + "@" + str(x.lineno)
            for x in traceback.extract_tb(exc.__traceback__)
            if Path(x.filename).parent == Path(__file__).parent
        ]
        causes.append(type(exc).__name__ + " " + " ".join(trace))
        exc = exc.__cause__ or exc.__context__
    return causes


def collect(output, path):
    names = []
    for src in sorted(output.glob("*.png")):
        require(
            src.is_file() and not src.is_symlink() and re.fullmatch("[a-z0-9-]+[.]png", src.name)
        )
        dest = path / ("office-" + src.name)
        require(not dest.exists())
        shutil.copyfile(src, dest)
        names.append(dest.name)
    return names


async def main():
    require(
        sys.platform == "linux"
        and os.geteuid() != 0
        and os.getenv("GHOSTCO_BROWSER_CHANNEL") == "chrome"
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track", nargs="+", choices=TRACKS, default=TRACKS)
    tracks = parser.parse_args().track
    require(len(tracks) == len(set(tracks)))
    dest = Path(os.environ["GHOSTCO_SCREEN_DIR"]).resolve()
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not any(dest.iterdir()))
    if {"ceo", "lead"}.intersection(tracks):
        docker("pull", IMAGE, timeout=180)
    outcomes = {}
    for name in tracks:
        with tempfile.TemporaryDirectory(prefix="lab-journey-") as tmp:
            root = Path(tmp).resolve()
            folder = root / "project"
            output = root / "shots"
            folder.mkdir()
            output.mkdir()
            try:
                await run(name, folder, output)
            except Exception as exc:  # noqa: BLE001 - isolate each disposable lab and redact failures
                print("FAIL journey", name, details(exc), flush=True)
                outcomes[name] = {"passed": False}
            else:
                print("PASS journey", name, flush=True)
                outcomes[name] = {"passed": True}
            outcomes[name]["screens"] = collect(output, dest)
    (dest / "office-layout.json").write_text(
        json.dumps(outcomes, indent=2) + "\n", encoding="utf-8"
    )
    if not all(row["passed"] and row["screens"] for row in outcomes.values()):
        raise SystemExit("One or more journeys failed or lacks screen evidence")


if __name__ == "__main__":
    asyncio.run(main())
