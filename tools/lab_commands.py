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
    ("!review 2", "!review 2", "!review 2"),
    ("!Dev　修正を相談", "!Dev　修正を相談", "!Dev　修正を相談"),
    ("!models set single local", "!models set single local", "!models set single local"),
    ("一覧は !members で確認", "一覧は !members で確認", "!members"),
    ("!membersExtra", "!membersExtra", None),
    ("!unknown", "!unknown", None),
    ("`!usage`", "!usage", None),
    ("```\n!review 2\n```", "!review 2", None),
    ("    !usage", "!usage", None),
    ("\t!review 2", "!review 2", None),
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
    require(await mark.text_content() == command and command in text)
    require(await body.evaluate("el => el.scrollWidth <= el.clientWidth + 1"))
    require(
        await mark.evaluate(
            """(el, expected) => {
                const selection = window.getSelection();
                const range = document.createRange();
                range.selectNodeContents(el);
                selection.removeAllRanges();
                try {
                    selection.addRange(range);
                    if (selection.toString() !== expected) return false;
                } finally {
                    selection.removeAllRanges();
                }
                const css = getComputedStyle(el);
                const controls = 'a, button, [role="button"], [role="link"]';
                const rect = el.getClientRects()[0];
                if (!rect || !rect.width || !rect.height) return false;
                const hit = document.elementFromPoint(rect.x + rect.width/2, rect.y + rect.height/2);
                return Number(css.fontWeight) >= 600 && Number(css.opacity) > 0 &&
                    css.backgroundColor !== 'transparent' &&
                    !/^rgba\\(.*?,\\s*0\\)$/.test(css.backgroundColor) &&
                    !el.closest(controls) && !el.querySelector(controls) &&
                    el.contains(hit);
            }""",
            command,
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


async def _style_changes(mm, page, root):
    """Read the same live post through each color mode, then remove the plugin."""
    from ghostco.plugin import ID

    body = page.locator(f'{_MAIN} [id="postMessageText_{root}"]')
    command = body.locator("strong.gc-chat-command")
    await page.locator("#global-header .gc-palette").click()
    dialog = page.locator("#gc-workspace[open]")
    colors = set()
    for key in ("native", "mint", "apricot", "violet", "pastel"):
        await dialog.locator(f'[data-swatch="{key}"]').click()
        await expect(page.locator("html")).to_have_attribute("data-gc-palette", key)
        await expect(command).to_have_text("!members")
        colors.add(await command.evaluate("el => getComputedStyle(el).backgroundColor"))
    require(len(colors) == 5)
    await page.keyboard.press("Escape")
    await expect(dialog).to_be_hidden()
    try:
        await page.emulate_media(forced_colors="active")
        await expect(command).to_have_css("outline-style", "solid")
        await expect(command).to_be_visible()
    finally:
        await page.emulate_media(forced_colors="none")

    text = "!ask " + ("展示会で必要な備品を担当ごとに教えてください。" * 7)
    follow = await mm.post(text, root=root, channel=(await mm.api(f"/posts/{root}"))["channel_id"])
    pid = follow["id"]
    await _check(page, _THREAD, pid, text, text)
    long_body = page.locator(f'{_THREAD} [id="rhsPostMessageText_{pid}"]')
    selected = await long_body.evaluate("""el => {
        const selection = window.getSelection();
        const range = document.createRange();
        range.selectNodeContents(el.querySelector('p') || el);
        selection.removeAllRanges();
        selection.addRange(range);
        const value = selection.toString();
        selection.removeAllRanges();
        return el.scrollWidth <= el.clientWidth + 1 ? value : null;
    }""")
    require(selected == text and (await mm.api(f"/posts/{pid}"))["message"] == text)
    await mm.api(f"/plugins/{ID}/disable", method="POST")
    try:
        await expect(page.locator("#ghostco-wallpaper")).to_have_count(0, timeout=12000)
        await expect(page.locator(".gc-channel-icon, .gc-chat-command")).to_have_count(0)
        await expect(page.locator("#sidebarItem_lab-office i.icon-lock-outline")).to_be_visible()
        await expect(page.locator("#sidebarItem_town-square i.icon-globe")).to_be_visible()
        await expect(body).to_have_text("!members")
    finally:
        await mm.api(f"/plugins/{ID}/enable", method="POST")
    print("PASS command palettes, forced colors, long selection and plugin removal", flush=True)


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
        for source, text, command in _CASES[:5]:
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
        await _capture(mm, page, output / "office-commands-desktop-thread.png")
        # Keep the invalid input and code samples out of the user-facing capture.
        for source, text, command in _CASES[5:]:
            reply = await mm.post(source, root=root, channel=channel)
            require(reply["channel_id"] == channel and reply["root_id"] == root)
            require(reply["message"] == source)
            await _check(page, _THREAD, reply["id"], text, command)
        for pid, text, command in replies:
            await _check(page, _THREAD, pid, text, command)
        await _style_changes(mm, page, root)
        for pid, text, _cmd in replies[:4]:
            require((await mm.api(f"/posts/{pid}"))["message"] == text)
        print(
            "PASS styled desktop parent and thread commands, original posts and code examples",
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
