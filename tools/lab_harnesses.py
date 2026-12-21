"""Disposable Mattermost DM checks. Only the two inference adapters are scripted."""

import asyncio
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ghostco import briefs, cli, harnesses
from ghostco.config import Settings
from ghostco.ledger import Ledger, Scope
from ghostco.model import ModelConfig
from ghostco.names import DEFAULT_NAMES
from tools.acceptance import require
from tools.drive_evidence import record
from tools.lab_office import until

OPEN = "opencode/zero"
DEV = "zai/glm-5.4"
QA = "zhipu/glm-4.5"
ROUTES = {"research": OPEN, "dev": DEV, "qa": QA}
LONG_ID = "office-" + "local-model-" * 10 + "q"
ANSWER = (
    "**Room plan**\n\n"
    "- Reserve 12 seats.\n- Bring an `HDMI` adapter.\n\n"
    "> Confirm the room with the organizer."
)
SPEC = {
    "version": 1,
    "instances": {
        "free": OPEN,
        "pro": DEV,
        "check": QA,
        "offline": "setup",
        **{f"reserve{i}": DEV for i in range(16)},
    },
    "default": "free",
    "roles": {"dev": "pro", "qa": "check"},
}


async def _scenario(mm, settings, calls):
    screens = {}

    async def ask(text, *markers, root="", expected=None):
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
                    if expected:
                        owner_post = await mm.api(f"/posts/{p['id']}")
                        require(
                            all(
                                owner_post[key] == p[key]
                                for key in (
                                    "id",
                                    "channel_id",
                                    "user_id",
                                    "root_id",
                                    "message",
                                    "props",
                                )
                            )
                        )
                        props = owner_post["props"]
                        require(0 < len(p["message"]) <= 600 and p["message"].startswith("**"))
                        lang = props["ghostco_lang"]
                        require(lang in ("ja", "en"))
                        require(props["ghostco_reader"] == mm.owner)
                        require(props["ghostco_brief"] == expected.layout)
                        require((p["message"], props["ghostco_alt"]) == expected.localize(lang))
                        if expected.document:
                            require(props["ghostco_kind"] == "details")
                            require(body == expected.document and len(body) > 600)
                            require(all(model in body for model in (OPEN, DEV, QA)))
                        else:
                            require(body == p["message"] and not props.get("ghostco_drive"))
                        screens[expected.layout] = (p, expected)
                        return True
                    if all(marker in body for marker in markers):
                        if body == ANSWER:
                            require(
                                p["message"] == ANSWER and p["props"]["ghostco_kind"] == "answer"
                            )
                            require(not p["props"].get("ghostco_drive") and not p.get("file_ids"))
                            screens["answer"] = p
                        return True
            return False

        await until(received, 8)
        return topic

    async def directory(single):
        registry = harnesses.Registry.load(settings.home)
        require(
            {role: registry.label(role) for role in harnesses.ROLES}
            == {"single": DEV if single == "pro" else OPEN, **ROUTES}
        )
        expected = registry.reply("!models", DEFAULT_NAMES)
        require(expected.document and expected.layout == "directory")
        for role, alias in (
            ("single", single),
            ("research", "free"),
            ("dev", "pro"),
            ("qa", "check"),
        ):
            name = DEFAULT_NAMES.name(harnesses.ROLES[role])
            for lang, body in (("ja", expected.ja), ("en", expected.en)):
                require(f"**{briefs.display(name, lang)}** ({role})　`{alias}`" in body)
        await ask("!models", expected=expected)

    await directory("free")
    await ask("!desk", expected=briefs.owner_menu("リン"))
    require(not calls)
    first = await ask("最初の確認です。", "LAB-1")
    require(calls == [OPEN])
    saved = briefs.saved("リン", "single", "pro", DEV, harnesses._prerequisites(DEV))
    await ask("!models set single pro", expected=saved)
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
    listing = await mm.post("!models", channel=mm.foreign, token=mm.other)
    require(listing["user_id"] == mm.third and listing["channel_id"] == mm.foreign)
    # The subsequent owner command crosses the same bot WebSocket.
    await directory("pro")
    require(
        not any(
            p["root_id"] in (guest["id"], listing["id"]) and p["user_id"] == mm.bot
            for p in await mm.posts(mm.foreign)
        )
    )
    require(harnesses.Registry.load(settings.home).label("single") == DEV and len(calls) == 6)
    await ask("!models set single unregistered", expected=briefs.models_help("alias"))
    await directory("pro")
    require(harnesses.Registry.load(settings.home).label("single") == DEV and len(calls) == 6)

    if destination := os.getenv("GHOSTCO_SCREEN_DIR"):
        from tools.lab_briefs import capture

        await ask("What should I prepare for the meeting?", ANSWER)
        require(len(calls) == 7 and calls[-1] == DEV)
        original = screens["saved"]
        await ask(
            "!models set dev offline",
            expected=briefs.saved("タクミ", "dev", "offline", LONG_ID, ("", "")),
        )
        screens["long"] = screens["saved"][0]
        screens["saved"] = original
        require(len(calls) == 7 and len(LONG_ID) == 128)
        await capture(mm, screens, Path(destination).resolve(), DEV, LONG_ID)


async def exercise(mm, folder: Path):
    """Run after lab_speakers.run, with a fresh sibling directory."""
    from tools.lab_speakers import ready

    require(re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}", mm.site))
    require(str(mm.client.base_url).rstrip("/") == mm.site)
    require(mm.dm != mm.foreign and len({mm.owner, mm.bot, mm.third}) == 3)
    calls = []

    def response(target, model):
        calls.append(target)
        content = json.dumps({"summary": ANSWER if len(calls) == 7 else f"LAB-{len(calls)}"})
        return {
            "model": model,
            "usage": {"prompt_tokens": 11, "completion_tokens": 2},
            "choices": [{"message": {"content": content}}],
        }

    async def glm(provider, name, messages):
        return response(f"{provider}/{name}", name)

    async def opencode(model, messages):
        return response(model, model)

    async with asyncio.timeout(165 if os.getenv("GHOSTCO_SCREEN_DIR") else 60):
        folder.mkdir(mode=0o700)
        try:
            with TemporaryDirectory(dir=folder) as scratch:
                home = Path(scratch).resolve() / "state"
                workspace = home.parent / "work"
                workspace.mkdir()
                home.mkdir(mode=0o700)
                ModelConfig("http://127.0.0.1:1/v1", LONG_ID).save(home)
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
