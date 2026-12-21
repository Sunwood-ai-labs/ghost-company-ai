"""Inspect real owner DM replies in the disposable lab's installed web app."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.async_api import async_playwright, expect

from tools.acceptance import require
from tools.journey_ui import enter_site, walkthrough
from tools.lab_commands import _capture
from tools.lab_mattermost import Lab, local_site
from tools.lab_office_screen import _prepare_user, lab_chrome, lab_session


async def _thread(page, mm, post):
    pid = post["id"]
    require(re.fullmatch("[a-z0-9]{26}", pid) is not None)
    require(post["user_id"] == mm.bot and post["channel_id"] == mm.dm)
    await page.goto(f"{mm.site}/labteam/pl/{pid}", wait_until="domcontentloaded", timeout=15000)
    thread = page.locator("#threadViewerScrollContainer")
    await enter_site(page, thread)
    await walkthrough(page)
    await page.evaluate("document.fonts.ready.then(() => true)")
    return thread.locator(f'[id$="{pid}"].post-message__text')


async def _check(page, mm, post, expected, output, model):
    parent = await _thread(page, mm, post)
    layout = expected.layout
    node = parent.locator("xpath=..").locator(f".gc-rich.gc-brief.gc-{layout}:visible")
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


async def _ordinary(page, mm, post, output):
    source = await _thread(page, mm, post)
    reply = source.locator("xpath=..").locator(".gc-rich:visible")
    await expect(reply).to_have_count(1)
    await expect(source).to_be_hidden()
    await expect(reply.locator("strong")).to_have_text("Room plan")
    await expect(reply.locator("li")).to_have_text(["Reserve 12 seats.", "Bring an HDMI adapter."])
    await expect(reply.locator("code")).to_have_text("HDMI")
    await expect(reply.locator("blockquote")).to_have_text("Confirm the room with the organizer.")
    await expect(reply.locator("a,button,pre,iframe,.gc-chat-command")).to_have_count(0)
    await expect(reply).to_have_attribute("lang", "en")
    await expect(reply).to_be_in_viewport(ratio=0.98)
    require((await mm.api(f"/posts/{post['id']}"))["message"] == post["message"])
    await _capture(mm, page, output / "office-brief-answer-en.png")


async def _enter_thread(page, region, more):
    # Mattermost focuses its channel editor on a permalink jump. Ctrl+F6 is
    # the web client's shortcut for moving between its navigation regions.
    # Enter the thread with the keyboard before traversing its controls.
    async def location():
        return await page.evaluate("""() => {
            const node = document.activeElement;
            if (node.closest('#threadViewerScrollContainer')) return 'posts';
            if (node.closest('#rhsContainer, .sidebar--right'))
                return node.matches('textarea,[contenteditable=true]') ? 'editor' : 'panel';
            return 'outside';
        }""")

    where = await location()
    for _ in range(12):
        if where != "outside":
            break
        await page.keyboard.press("Control+F6")
        where = await location()
    print(f"Keyboard workspace region {where}", flush=True)
    if where == "outside":
        raise AssertionError("thread is unreachable from the keyboard")
    # A region can land on a composer toolbar button as well as a textarea.
    # In either case go back towards the post, not into the channel sidebar.
    reverse = await region.evaluate(
        "box => !!(box.compareDocumentPosition(document.activeElement) & Node.DOCUMENT_POSITION_FOLLOWING)"
    )
    step = "Shift+Tab" if reverse else "Tab"
    print(f"Keyboard enters post via {step}", flush=True)
    for _ in range(36):
        if (
            await region.evaluate("e => e.matches(':focus')", timeout=1500)
            and not await more.is_visible()
        ):
            return
        # Mattermost moves focus to the highlighted post on the first
        # Shift+Tab keyup. Tab then enters that post from its beginning.
        if step == "Shift+Tab" and await region.evaluate(
            "el => el.closest('.post.a11y__section') === document.activeElement"
        ):
            step = "Tab"
        if await more.count() and await more.evaluate("e => e.matches(':focus')"):
            await page.keyboard.press("Enter")
            await more.wait_for(state="hidden", timeout=2500)
            step = "Shift+Tab"
        await page.keyboard.press(step)
    raise AssertionError("code demo is unreachable within the thread")


async def _keyboard(mm, page, output):
    # Exercise a real member's mixed post. Never turn execution records into examples.
    lines = ["  column " + "x" * 140, "", *(f"    row {i:02d}" for i in range(26))]
    code = "\n".join(lines)
    root = await mm.post("Keyboard inspection", channel=mm.group, token=mm.other)
    post = await mm.post(
        "```text\n" + code + "\n```\n\n```mermaid\nflowchart LR\nA --> B\n```",
        root["id"],
        channel=mm.group,
        token=mm.other,
    )
    require(post["channel_id"] == mm.group and post["user_id"] == mm.third)
    await page.goto(
        f"{mm.site}/labteam/pl/{post['id']}", wait_until="domcontentloaded", timeout=15000
    )
    thread = page.locator("#threadViewerScrollContainer")
    await enter_site(page, thread)
    article = thread.locator(f'[id$="{post["id"]}"].post-message__text ~ .gc-rich:visible')
    region = article.locator(":scope > pre[tabindex='0']")
    await expect(region).to_have_count(1)
    # The zoom extension is scoped by browser origin. Check it again after the jump.
    require(
        await page.evaluate("innerWidth === 640 && matchMedia('(forced-colors: active)').matches")
    )
    await expect(region).to_have_accessible_name(re.compile("Code block|コードブロック"))
    require(await region.text_content() == code)
    # Wait for the permalink jump and lazy diagram layout before measuring focus.
    await walkthrough(page)
    await page.evaluate("document.fonts.ready.then(() => true)")
    await article.frame_locator("iframe").locator("svg").first.wait_for(timeout=11500)
    more = article.locator(
        "xpath=ancestor::*[contains(@class,'post-message--collapsed')][1]"
    ).locator("#showMoreButton")
    toggle = article.locator("figure button")
    await _capture(mm, page, output / "office-brief-forced-200-keyboard-start.png")
    await article.evaluate("""article => {
        window.gcFocusTrace = [];
        document.addEventListener('focusin', e => {
            const tag = e.target.tagName;
            const role = e.target.matches('.gc-rich > pre') ? 'source' :
                e.target.matches('.gc-figure button') ? 'toggle' :
                e.target.closest('.gc-rich') ? 'article' : 'other';
            const where = article.contains(e.target) ? 'target' :
                e.target.closest('#threadViewerScrollContainer') ? 'thread' :
                e.target.closest('#rhsContainer, .sidebar--right') ? 'panel' : 'other';
            if (window.gcFocusTrace.length < 150) window.gcFocusTrace.push([tag, role, where]);
        });
    }""")
    try:
        await _enter_thread(page, region, more)
        await expect(region).to_be_focused()
        await page.keyboard.press("Tab")
        await expect(toggle).to_be_focused()
        await page.keyboard.press("Shift+Tab")
    finally:
        trace = await page.evaluate("""() => {
            const seen = window.gcFocusTrace;
            return [seen.length, seen.filter(item=>item[1] !== 'other' || item[2] !== 'other').slice(-12), seen.slice(0,4), seen.slice(-3)];
        }""")
        print(f"Keyboard focus order (total, rich content, last three) {trace}", flush=True)
    await expect(region).to_be_focused()
    require(
        await region.evaluate("""el => el.matches(':focus-visible') &&
        getComputedStyle(el).outlineStyle !== 'none' &&
        el.scrollWidth > el.clientWidth && el.scrollHeight > el.clientHeight""")
    )
    require(
        await region.evaluate("""el => {
        const box=el.getBoundingClientRect();
        return el.matches(':focus-visible') && box.bottom<=innerHeight && box.top>=0 &&
            [box.top+3, box.y+box.height/2, box.bottom-3].every(y =>
                el.contains(document.elementFromPoint(box.x+box.width/2,y)));
    }""")
    )
    for key, axis in (("ArrowRight", "scrollLeft"), ("ArrowDown", "scrollTop")):
        await page.keyboard.press(key)
        await page.wait_for_function(
            """axis => {
                const el = document.activeElement;
                return el.matches('pre:focus-visible') && el[axis] > 0;
            }""",
            arg=axis,
            timeout=3000,
        )
        await expect(region).to_be_focused()
        print(f"PASS code pane {key}", flush=True)
    require(
        await region.evaluate("""el => {
        const r = new Range(), s = getSelection();
        r.selectNodeContents(el); s.removeAllRanges(); s.addRange(r);
        try { return s.toString() === el.textContent &&
            document.documentElement.scrollWidth <= innerWidth+1; }
        finally { s.removeAllRanges(); }
    }""")
    )
    await _capture(mm, page, output / "office-brief-forced-200-keyboard.png")
    await page.keyboard.press("Tab")
    await expect(toggle).to_be_focused()
    print("PASS mixed post code focus, scroll both axes and select verbatim", flush=True)


async def _display_modes(mm, page, output):
    """Hold the post and zoom fixed while comparing the two accessibility settings."""
    thread = page.locator("#threadViewerScrollContainer")

    async def verify(forced, contrast, wallpaper):
        state = await thread.evaluate("""node => [
            innerWidth, devicePixelRatio, document.documentElement.dataset.gcPalette,
            matchMedia('(forced-colors: active)').matches, matchMedia('(prefers-contrast: more)').matches,
            getComputedStyle(node).backgroundImage.includes("data:image/png;base64,")
        ]""")
        require(state == [640, 2, "pastel", forced, contrast, wallpaper])

    await verify(True, True, False)
    try:
        await page.emulate_media(forced_colors="none", contrast="more")
        await verify(False, True, False)
        await page.emulate_media(forced_colors="none", contrast="no-preference")
        await verify(False, False, True)
        await _capture(mm, page, output / "office-brief-pastel-200.png")
    finally:
        await page.emulate_media(forced_colors="active", contrast="more")
    await verify(True, True, False)
    print("PASS same DM at 200%: pastel wallpaper restored without changing palette", flush=True)


async def _access(pw, mm, post, output, identifier):
    from tools.lab_journeys import magnified, zoom

    with TemporaryDirectory() as folder:
        context = await magnified(pw, Path(folder))
        try:
            await lab_session(mm, context)
            page = context.pages[0]
            page.set_default_timeout(10000)
            source = await _thread(page, mm, post)
            await zoom(context, page)
            card = source.locator("xpath=..").locator(".gc-saved:visible")
            code = card.locator("code").filter(has_text=identifier)
            await expect(code).to_have_text(identifier)
            await code.evaluate("e=>e.scrollIntoView({block:'center'})")
            await expect(code).to_be_in_viewport(ratio=0.98)
            require(
                await code.evaluate("""el => {
                const r = new Range(), s = getSelection();
                r.selectNodeContents(el);
                s.removeAllRanges(); s.addRange(r);
                try {
                    return s.toString() === el.textContent &&
                        document.documentElement.scrollWidth <= innerWidth + 1 &&
                        r.getClientRects().length > 1 &&
                        [...r.getClientRects()].every(b => b.left >= 0 && b.right <= innerWidth) &&
                        el.closest('article').scrollWidth <= el.closest('article').clientWidth + 1;
                } finally { s.removeAllRanges(); }
            }""")
            )
            command = card.locator(".gc-chat-command").filter(has_text="!models")
            await expect(command).to_be_visible()
            require(
                await command.evaluate("""e=>!e.closest('button,a,[role=button]') &&
                getComputedStyle(e).outlineStyle !== 'none'""")
            )
            await _capture(mm, page, output / "office-brief-forced-200-model.png")
            await _display_modes(mm, page, output)
            print("PASS model ID 128 characters at 200% and forced colors", flush=True)
            await _keyboard(mm, page, output)
        finally:
            await context.close()


async def capture(mm, screens, output, model, long_id):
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
                await _ordinary(page, mm, screens["answer"], output)
            finally:
                await browser.close()
            await _access(pw, mm, screens["long"], output, long_id)
    finally:
        await mm.api(patch, {"locale": "ja"}, method="PUT")
        require((await mm.api("/users/me"))["locale"] == "ja")
