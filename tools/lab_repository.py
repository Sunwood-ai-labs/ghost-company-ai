"""End-to-end case tracking on isolated Mattermost and Gitea instances."""

import asyncio
import json
import os
import sys
import tempfile
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

from ghostco import cli, forge_config, forge_links
from ghostco.config import Settings
from ghostco.ledger import Ledger, Scope
from ghostco.model import ModelConfig
from tools import lab_gitea
from tools.acceptance import require
from tools.lab_mattermost import Lab, lab, local_site
from tools.lab_office import until


@asynccontextmanager
async def receiver(mm, settings, key):
    from tools.lab_speakers import ready

    with patch.dict(os.environ, GHOSTCO_FORGE_LAB=key):
        task = asyncio.create_task(cli.serve(settings, None))
        try:
            await ready(mm, task)
            require("GHOSTCO_FORGE_LAB" not in os.environ)
            yield
            require(not task.done())
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def query(mm, text, root="", layout="repository"):
    previous = {row["id"] for row in await mm.posts()} if root else set()
    request = await mm.post(text, root)
    topic = root or request["id"]
    require(
        request["user_id"] == mm.owner
        and request["channel_id"] == mm.dm
        and request["root_id"] == root
    )

    async def answer():
        for row in await mm.posts():
            if row["id"] not in previous and row["user_id"] == mm.bot and row["root_id"] == topic:
                reply = await mm.api("/posts/" + row["id"])
                require(reply["channel_id"] == mm.dm and reply["props"] == row["props"])
                props = reply["props"]
                require(props["ghostco_brief"] == layout and props["ghostco_reader"] == mm.owner)
                require(
                    not reply.get("file_ids")
                    and not ({"ghostco_kind", "ghostco_drive", "attachments"} & props.keys())
                )
                require(("ghostco_repository" in props) == (layout == "repository"))
                return reply
        return None

    return await until(answer, 16)


def verify(row, site, old, latest, outcome):
    props = row["props"]
    require(
        json.loads(props["ghostco_repository"])
        == {
            "base": site,
            "provider": "gitea",
            "repo": lab_gitea.PROJECT,
            "issue": 1,
            "pr": 2,
            "head": latest,
            "original": old,
        }
    )
    ja, en = (
        (row["message"], props["ghostco_alt"])
        if props["ghostco_lang"] == "ja"
        else (props["ghostco_alt"], row["message"])
    )
    require(outcome[0] in ja and outcome[1] in en)
    for body in (ja, en):
        require(old[:12] in body and latest[:12] in body and "!repo unlink" in body)
    require(("提出版が変わりました" in ja) == (old != latest))
    require(("The PR has changed" in en) == (old != latest))


async def _owner_guide(page, mm, output, lang, card):
    from playwright.async_api import expect

    from tools.lab_commands import _capture

    # Keep the host language. Changing it to match the reply hides font fallback bugs.
    async def family(node):
        return await node.evaluate("el => getComputedStyle(el).fontFamily")

    text = await family(card)
    mono = await family(card.locator(".gc-chat-command").first)
    require(text != mono and "monospace" in mono)
    require(await family(card.locator("code").first) == mono)
    # The phone's channel menu remains mounted behind the thread. Use its own header.
    trigger = (
        "#sbrSearchFormContainer .gc-pocket"
        if page.viewport_size["width"] <= 768
        else "#global-header .gc-home"
    )
    await page.locator(trigger).click()
    dialog = page.locator("#gc-workspace[open]")
    await dialog.locator('[data-go="desk"]').click()
    item = dialog.locator('details[data-command="!repo"]')
    label = item.locator("summary")
    await expect(label.locator("code")).to_have_text("!repo")
    require(await family(label.locator("code")) == mono)
    require(await family(label.locator("strong")) == text)
    await label.press("Enter")
    await expect(item).to_contain_text("!repo link NAME issue 12 pr 15")
    await item.scroll_into_view_if_needed()
    require(await dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1"))
    await expect(label).to_be_in_viewport(ratio=0.95)
    await _capture(mm, page, output / f"office-repository-guide-{lang}.png")


async def _screen(mm, output, row):
    from playwright.async_api import async_playwright, expect

    from tools.lab_briefs import _thread
    from tools.lab_commands import _capture
    from tools.lab_office_screen import _prepare_user, lab_chrome, lab_session
    from tools.lab_speakers import provision

    require((await mm.api("/users/me"))["id"] == mm.owner)
    # Provision the same CEO and employee portraits as the other office screens.
    await provision(mm)
    await _prepare_user(mm, mm.owner, mm.admin)
    output.mkdir(parents=True, exist_ok=True)
    data = json.loads(row["props"]["ghostco_repository"])
    base = data["base"] + "/" + lab_gitea.PROJECT + "/"
    expected = [
        base + path
        for path in ["issues/1", "pulls/2", "commit/" + data["head"], "commit/" + data["original"]]
    ]
    async with async_playwright() as pw:
        browser = await lab_chrome(pw)
        try:
            for lang, width, height in (("en", 1440, 960), ("ja", 390, 844)):
                await mm.api(f"/users/{mm.owner}/patch", {"locale": lang}, method="PUT")
                context = await browser.new_context(
                    viewport={"width": width, "height": height},
                    locale="en-US" if lang == "en" else "ja-JP",
                    service_workers="block",
                )
                try:
                    await lab_session(mm, context)
                    page = await context.new_page()
                    page.set_default_timeout(10000)
                    parent = await _thread(page, mm, row)
                    card = parent.locator("xpath=..").locator(".gc-brief.gc-repository:visible")
                    await expect(card).to_have_count(1)
                    await expect(card).to_contain_text(
                        "The PR has changed" if lang == "en" else "提出版が変わりました"
                    )
                    await expect(card).to_contain_text(
                        "Reported checks passed" if lang == "en" else "取得した検査は合格"
                    )
                    await expect(card.locator("strong.gc-chat-command")).to_have_text(
                        ["!repo", "!repo unlink"]
                    )
                    require(
                        await card.locator("strong.gc-chat-command").evaluate_all(
                            """commands => commands.every(command => {
                                const range = document.createRange();
                                range.selectNodeContents(command);
                                const lines = new Set([...range.getClientRects()].map(r => r.top));
                                if (lines.size !== 1 || command.scrollWidth > command.clientWidth + 1) return false;
                                const label = command.previousSibling;
                                if (label?.nodeType !== Node.TEXT_NODE || !label.textContent.trim()) return false;
                                const start = label.textContent.search(/\\S/);
                                range.setStart(label, start);
                                range.setEnd(label, label.textContent.trimEnd().length);
                                return [...range.getClientRects()].every(r =>
                                    Math.abs(r.top - command.getBoundingClientRect().top) < 5);
                            })"""
                        )
                    )
                    links = card.locator(".gc-repository-links a")
                    require(await links.evaluate_all("nodes=>nodes.map(a=>a.href)") == expected)
                    require(
                        await links.evaluate_all(
                            "nodes=>nodes.every(a=>a.target==='_blank'&&a.rel==='noopener noreferrer')"
                        )
                    )
                    await card.scroll_into_view_if_needed()
                    require(
                        await card.evaluate(
                            "n=>n.scrollWidth<=n.clientWidth+1 && document.documentElement.scrollWidth<=innerWidth+1"
                        )
                    )
                    await expect(card).to_be_in_viewport(ratio=0.98)
                    await _capture(mm, page, output / f"office-repository-{lang}.png")
                    await _owner_guide(page, mm, output, lang, card)
                finally:
                    await context.close()
        finally:
            await browser.close()
            await mm.api(f"/users/{mm.owner}/patch", {"locale": "ja"}, method="PUT")


async def exercise(mm, folder):
    require(isinstance(mm, Lab) and local_site(mm.site.removeprefix("http://")) == mm.site)
    require(str(mm.client.base_url).rstrip("/") == mm.site and mm.dm != mm.foreign)
    require((await mm.api("/users/me"))["username"] == "ceo")
    home = folder / "state"
    work = folder / "workspace"
    work.mkdir(parents=True)
    home.mkdir(mode=0o700)
    ModelConfig("http://127.0.0.1:1/v1", "unused").save(home)
    settings = Settings(home, work, mm.site, mm.owner, mm.token)
    async with asyncio.timeout(240), lab_gitea.local_gitea() as (site, client, key):
        old = await lab_gitea.create(client)
        target = forge_config.Repository(
            "workshop", "gitea", site, lab_gitea.PROJECT, "GHOSTCO_FORGE_LAB"
        )
        forge_config.add(home, target)
        cmd = "!repo link workshop issue 1 pr 2"
        async with receiver(mm, settings, key):
            guest = await mm.post(cmd, channel=mm.foreign, token=mm.other)
            initial = await query(mm, cmd)
            root = initial["root_id"]
            verify(initial, site, old, old, ("失敗", "Failed"))
            require(
                not any(
                    p["user_id"] == mm.bot and p["root_id"] == guest["id"]
                    for p in await mm.posts(mm.foreign)
                )
            )
            await query(mm, "!repo", layout="help")
            await query(mm, cmd, root, "warning")
            current = await lab_gitea.change(client, old)
            verify(
                await query(mm, "!repo", root),
                site,
                old,
                current,
                ("検査なし", "No checks reported"),
            )
        await lab_gitea.check(client, current, "success")
        async with receiver(mm, settings, key):
            fresh = await query(mm, "!repo", root)
            verify(fresh, site, old, current, ("取得した検査は合格", "Reported checks passed"))
            scope = Scope(mm.site, mm.owner, mm.dm, root)
            require(
                forge_links.read(home, scope).head == old
                and Ledger(settings.ledger).latest(scope) is None
            )
            print("PASS repository DM original and current heads after restart", flush=True)
            if location := os.environ.get("GHOSTCO_SCREEN_DIR"):
                await _screen(mm, Path(location).resolve(), fresh)
                print("PASS repository screen links=4 en=1440 ja=390", flush=True)
            await query(mm, "!repo unlink", root, "help")
            require(forge_links.read(home, scope) is None)
            require(
                (await client.get(lab_gitea.REPO + "/pulls/2"))
                .raise_for_status()
                .json()["head"]["sha"]
                == current
            )
    print(
        "PASS repository real_gitea=true guest_ignored=true checks=failed,none,passed pinned_after_restart=true unlink=local",
        flush=True,
    )


async def main():
    require(sys.platform == "linux" and os.geteuid() != 0)
    with tempfile.TemporaryDirectory(prefix="repository-lab-") as folder:
        async with lab() as mm:
            await exercise(mm, Path(folder))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - only show test locations, never report private payloads
        lines = [
            f"{Path(f.filename).stem}@{f.lineno}"
            for f in traceback.extract_tb(exc.__traceback__)
            if Path(f.filename).parent == Path(__file__).parent
        ]
        raise SystemExit(f"FAIL repository {type(exc).__name__} at {lines}") from None
