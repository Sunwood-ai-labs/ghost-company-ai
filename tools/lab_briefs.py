"""Inspect real owner DM replies in the disposable lab's installed web app."""

import re

from playwright.async_api import async_playwright, expect

from tools.acceptance import require
from tools.journey_ui import enter_site, walkthrough
from tools.lab_commands import _capture
from tools.lab_mattermost import Lab, local_site
from tools.lab_office_screen import _prepare_user, lab_chrome, lab_session


async def _check(page, mm, post, expected, output, model):
    pid = post["id"]
    require(re.fullmatch("[a-z0-9]{26}", pid) is not None)
    require(post["user_id"] == mm.bot and post["channel_id"] == mm.dm)
    await page.goto(f"{mm.site}/labteam/pl/{pid}", wait_until="domcontentloaded", timeout=15000)
    thread = page.locator("#threadViewerScrollContainer")
    await enter_site(page, thread)
    await walkthrough(page)
    layout = expected.layout
    node = thread.locator(
        f'[id$="{pid}"].post-message__text ~ .gc-rich.gc-brief.gc-{layout}:visible'
    )
    await expect(node).to_have_count(1)
    await page.evaluate("document.fonts.ready.then(() => true)")
    await node.scroll_into_view_if_needed()
    await expect(node).to_be_in_viewport(ratio=0.98)
    body = await node.inner_text()
    # File names are preserved in all languages. Only the fixed reply is localized.
    if expected.document:
        await expect(node.locator(".gc-file-links button")).to_have_count(1)
        body = await node.evaluate("""node => {
            const copy = node.cloneNode(true);
            copy.querySelector('.gc-file-links').remove();
            return copy.textContent;
        }""")
    require(not re.search(r"[ぁ-ヿ一-龯]|\*\*|`", body))
    for title in re.findall(r"\*\*([^*]+)\*\*", expected.en):
        await expect(node.locator("strong").filter(has_text=title).first).to_be_visible()
    command = (
        node.locator("strong.gc-chat-command").filter(has_text=re.compile(r"^!models\b")).first
    )
    await expect(command).to_be_visible()
    require(
        await node.evaluate("""el => {
        const controls = 'a,button,[role="button"],[role="link"],[onclick]';
        return ![...el.querySelectorAll(controls)].some(c => !c.closest('.gc-file-links')) &&
            !el.closest(controls) &&
            el.scrollWidth <= el.clientWidth + 1 &&
            document.documentElement.scrollWidth <= innerWidth + 1;
    }""")
    )
    if layout == "saved":
        code = node.locator("code").filter(has_text=re.compile("^" + re.escape(model) + "$"))
        await expect(code).to_be_visible()
        require(
            await code.evaluate("""el => {
            const selection = getSelection(), range = new Range();
            range.selectNodeContents(el);
            selection.removeAllRanges();
            try {
                selection.addRange(range);
                return getComputedStyle(el).userSelect !== 'none' &&
                    selection.toString() === el.textContent;
            } finally { selection.removeAllRanges(); }
        }""")
        )
    elif layout == "directory":
        for name, role, alias in (
            ("Rin", "single", "pro"),
            ("Shiori", "research", "free"),
            ("Takumi", "dev", "pro"),
            ("Mio", "qa", "check"),
        ):
            row = node.locator("li").filter(has_text=name)
            await expect(row).to_be_in_viewport(ratio=0.98)
            require(f"{name} ({role}) {alias}" in " ".join((await row.inner_text()).split()))
    if layout in ("saved", "directory"):
        require(
            not re.search(
                r"!(?:approve|reject)\s+[a-f0-9]{8}|R-[0-9A-F]{4}-[0-9A-F]{4}",
                await page.locator("body").inner_text(),
                re.IGNORECASE,
            )
        )
        await _capture(mm, page, output / f"office-brief-{layout}-en.png")


async def capture(mm, screens, output, model):
    require(isinstance(mm, Lab) and local_site(mm.site.removeprefix("http://")) == mm.site)
    require(str(mm.client.base_url).rstrip("/") == mm.site)
    owner = await mm.api("/users/me")
    require(owner["id"] == mm.owner and owner["username"] == "ceo")
    dm = await mm.api(f"/channels/{mm.dm}")
    require(dm["type"] == "D" and dm["id"] == mm.dm)
    require(set(dm["name"].split("__")) == {mm.owner, mm.bot})
    await _prepare_user(mm, mm.owner, mm.admin)
    output.mkdir(parents=True, exist_ok=True)
    patch = f"/users/{mm.owner}/patch"
    try:
        await mm.api(patch, {"locale": "en"}, method="PUT")
        require((await mm.api("/users/me"))["locale"] == "en")
        async with async_playwright() as pw:
            browser = await lab_chrome(pw)
            try:
                context = await browser.new_context(
                    viewport={"width": 1366, "height": 768},
                    device_scale_factor=1,
                    locale="en-US",
                    service_workers="block",
                )
                await lab_session(mm, context)
                page = await context.new_page()
                page.set_default_timeout(10000)
                for layout in ("saved", "directory", "warning", "menu"):
                    post, expected = screens[layout]
                    await _check(page, mm, post, expected, output, model)
            finally:
                await browser.close()
    finally:
        await mm.api(patch, {"locale": "ja"}, method="PUT")
        require((await mm.api("/users/me"))["locale"] == "ja")
