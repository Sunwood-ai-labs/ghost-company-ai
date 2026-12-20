"""Check command styling in an already authenticated private desktop lab room."""

import asyncio
import re
from pathlib import Path

from playwright.async_api import expect

from tools.acceptance import require
from tools.lab_mattermost import Lab, local_site

_MAIN = "#postListScrollContainer"
_THREAD = "#threadViewerScrollContainer"
_CASES = (
    ("!usage", "!usage", "!usage"),
    ("!review 2", "!review 2", "!review"),
    ("一覧は !members で確認", "一覧は !members で確認", None),
    ("!membersExtra", "!membersExtra", None),
    ("!unknown", "!unknown", None),
    ("`!usage`", "!usage", None),
    ("```\n!review 2\n```", "!review 2", None),
)


async def _target(mm, page, channel):
    require(isinstance(mm, Lab) and local_site(mm.site.removeprefix("http://")) == mm.site)
    require(str(mm.client.base_url).rstrip("/") == mm.site and bool(mm.admin and mm.owner))
    require(re.fullmatch("[a-z0-9]{26}", channel) is not None)
    room = await mm.api(f"/channels/{channel}")
    team = await mm.api("/teams/name/labteam")
    require(room["id"] == channel and room["type"] == "P" and room["team_id"] == team["id"])
    require((await mm.api("/users/me"))["id"] == mm.owner)
    require(page.url == f"{mm.site}/labteam/channels/{room['name']}")
    require(await page.evaluate("window.innerWidth >= 1024"))
    await page.locator(f"{_MAIN}:visible").wait_for(timeout=5000)


async def _check(page, panel, pid, text, command):
    selector = "postMessageText_" if panel == _MAIN else "rhsPostMessageText_"
    body = page.locator(f'{panel} [id="{selector}{pid}"].post-message__text:visible')
    await expect(body).to_be_visible(timeout=6000)
    await body.scroll_into_view_if_needed()
    await expect(body).to_be_in_viewport()
    if await body.locator("pre").count():
        require((await body.locator("pre").last.inner_text()).strip() == text)
    else:
        require((await body.inner_text()).rstrip("\n") == text)
    marks = body.locator(".gc-chat-command")
    await expect(marks).to_have_count(int(command is not None))
    if command is None:
        return
    mark = body.locator("strong.gc-chat-command")
    await expect(mark).to_be_visible()
    await expect(mark).to_be_in_viewport(ratio=0.95)
    require(await mark.text_content() == command)
    require(
        await mark.evaluate(
            """el => {
                const css = getComputedStyle(el);
                const controls = 'a, button, [role="button"], [role="link"]';
                const rect = el.getBoundingClientRect();
                const hit = document.elementFromPoint(rect.x + rect.width/2, rect.y + rect.height/2);
                return Number(css.fontWeight) >= 600 && Number(css.opacity) > 0 &&
                    css.backgroundColor !== 'transparent' &&
                    !/^rgba\\(.*?,\\s*0\\)$/.test(css.backgroundColor) &&
                    !el.closest(controls) && !el.querySelector(controls) &&
                    el.contains(hit);
            }"""
        )
    )


async def _capture(mm, page, path):
    from tools.lab_office_screen import _shot

    await page.mouse.move(1, 1)
    await page.evaluate("document.fonts.ready.then(() => true)")
    require(
        not re.search(r"!approve\s+\S+", await page.locator("body").inner_text(), re.IGNORECASE)
    )
    require(not path.exists())
    await _shot(page, mm, path)
    require(path.stat().st_size > 0)


async def _run(mm, page, channel, output):
    """Use a fresh private Lab channel with bots stopped and an open desktop channel page."""
    async with asyncio.timeout(60):
        await _target(mm, page, channel)
        output = Path(output)
        output.mkdir(parents=True, exist_ok=True)
        parent = await mm.post("!members", channel=channel)
        require(parent["message"] == "!members")
        require(parent["channel_id"] == channel and not parent["root_id"])
        root = parent["id"]
        await _check(page, _MAIN, root, "!members", "!members")
        await _capture(mm, page, output / "office-commands-desktop.png")

        replies = []
        for source, text, command in _CASES:
            reply = await mm.post(source, root=root, channel=channel)
            require(reply["channel_id"] == channel and reply["root_id"] == root)
            require(reply["message"] == source)
            replies.append((reply["id"], text, command))

        post = page.locator(f'{_MAIN} [id="post_{root}"]')
        await (
            post.locator(
                '[class*="reply-count"]:visible, [id*="replyCount"]:visible, button:visible'
            )
            .filter(has_text=re.compile(r"repl(?:y|ies)|返信", re.IGNORECASE))
            .first.click(timeout=7000)
        )
        await page.locator(f"{_THREAD}:visible").wait_for(timeout=5000)
        for label in ("了解", "いいえ、自分で調べます"):
            control = page.get_by_text(label, exact=True).first
            if await control.is_visible():
                await control.click()
        for pid, text, command in replies:
            await _check(page, _THREAD, pid, text, command)
        for pid, text, command in replies[:2]:
            await _check(page, _THREAD, pid, text, command)
        await _capture(mm, page, output / "office-commands-desktop-thread.png")
        for pid, text, _cmd in replies[:2]:
            require((await mm.api(f"/posts/{pid}"))["message"] == text)
        print(
            "PASS styled desktop parent and thread tokens, original posts and code examples",
            flush=True,
        )


async def exercise(mm, page, channel, output):
    """Check desktop commands without leaking response bodies or page content on failure."""
    try:
        await _run(mm, page, channel, output)
    except Exception as exc:  # noqa: BLE001 - redact HTTP and Playwright diagnostics
        import traceback

        steps = [
            frame.lineno
            for frame in traceback.extract_tb(exc.__traceback__)
            if frame.filename.endswith("lab_commands.py")
        ]
        raise RuntimeError(f"desktop_commands_{type(exc).__name__} steps={steps}") from None
