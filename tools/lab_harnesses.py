"""Disposable Mattermost DM checks. Only the two inference adapters are scripted."""

import asyncio
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ghostco import cli, harnesses
from ghostco.config import Settings
from ghostco.ledger import Ledger, Scope
from tools.acceptance import require
from tools.drive_evidence import record
from tools.lab_office import until

OPEN = "opencode/zero"
DEV = "zai/glm-5.4"
QA = "zhipu/glm-4.5"
ROUTES = {"research": OPEN, "dev": DEV, "qa": QA}
SPEC = {
    "version": 1,
    "instances": {"free": OPEN, "pro": DEV, "check": QA},
    "default": "free",
    "roles": {"dev": "pro", "qa": "check"},
}


async def _scenario(mm, settings, calls):
    async def ask(text, *markers, root=""):
        previous = {p["id"] for p in await mm.posts()} if root else set()
        post = await mm.post(text, root)
        require(post["user_id"] == mm.owner and post["channel_id"] == mm.dm)
        require(post["root_id"] == root)
        topic = root or post["id"]

        async def received():
            for p in await mm.posts():
                if (
                    p["id"] not in previous
                    and p["channel_id"] == mm.dm
                    and p["root_id"] == topic
                    and p["user_id"] == mm.bot
                ):
                    body = await record(mm, p)
                    if all(marker in body for marker in markers):
                        return True
            return False

        await until(received, 8)
        return topic

    await ask("!models", "(single)  free", "(research)", "(dev)", "(qa)", OPEN, DEV, QA)
    require(not calls)
    first = await ask("最初の確認です。", "LAB-1")
    require(calls == [OPEN])
    await ask("!models set single pro", "保存しました", "(single)  pro", DEV)
    require(harnesses.Registry.load(settings.home).label("single") == DEV and calls == [OPEN])
    await ask("続きの確認です。", "LAB-2", root=first)
    require(calls == [OPEN, OPEN])
    await ask("別件の確認です。", "LAB-3")
    require(calls == [OPEN, OPEN, DEV])

    topic = await ask("!consult 検査の観点を教えてください。", "DONE")
    require(sorted(calls[3:]) == sorted(ROUTES.values()))
    ledger = Ledger(settings.ledger)
    job = ledger.latest(Scope(mm.site, mm.owner, mm.dm, topic))
    require(job and job.state == "DONE")
    rows = ledger.call_history(job.job_id)[1]
    require(len(rows) == 3 and {r["role"]: r["model"] for r in rows} == ROUTES)
    await ask("!usage", *ROUTES.values(), root=topic)
    require(len(calls) == 6)

    guest = await mm.post("!models set single free", channel=mm.foreign, token=mm.other)
    require(guest["user_id"] == mm.third and guest["channel_id"] == mm.foreign)
    # The subsequent owner command crosses the same bot WebSocket.
    await ask("!models", "(single)  pro", DEV)
    require(
        not any(
            p["root_id"] == guest["id"] and p["user_id"] == mm.bot
            for p in await mm.posts(mm.foreign)
        )
    )
    require(harnesses.Registry.load(settings.home).label("single") == DEV and len(calls) == 6)
    await ask("!models set single unregistered", "Choose a role and a listed connection")
    await ask("!models", "(single)  pro", DEV)
    require(harnesses.Registry.load(settings.home).label("single") == DEV and len(calls) == 6)


async def exercise(mm, folder: Path):
    """Run after lab_speakers.run, with a fresh sibling directory."""
    from tools.lab_speakers import ready

    require(re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}", mm.site))
    require(str(mm.client.base_url).rstrip("/") == mm.site)
    require(mm.dm != mm.foreign and len({mm.owner, mm.bot, mm.third}) == 3)
    calls = []

    def response(target, model):
        calls.append(target)
        content = json.dumps({"summary": f"LAB-{len(calls)}"})
        return {
            "model": model,
            "usage": {"prompt_tokens": 11, "completion_tokens": 2},
            "choices": [{"message": {"content": content}}],
        }

    async def glm(provider, name, messages):
        return response(f"{provider}/{name}", name)

    async def opencode(model, messages):
        return response(model, model)

    async with asyncio.timeout(60):
        folder.mkdir(mode=0o700)
        try:
            with TemporaryDirectory(dir=folder) as scratch:
                home = Path(scratch).resolve() / "state"
                workspace = home.parent / "work"
                workspace.mkdir()
                home.mkdir(mode=0o700)
                harnesses.install(home, SPEC)
                settings = Settings(home, workspace, mm.site, mm.owner, mm.token)
                with (
                    patch("ghostco.glm_api.complete", glm),
                    patch("ghostco.opencode.complete", opencode),
                ):
                    task = asyncio.create_task(cli.serve(settings, None))
                    try:
                        await ready(mm, task)
                        await _scenario(mm, settings, calls)
                        require(not task.done())
                    finally:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
        finally:
            folder.rmdir()
    print(
        "PASS harnesses scripted_model=true pinned_dm=true consult=3 guest_ignored=true invalid_calls=0",
        flush=True,
    )
