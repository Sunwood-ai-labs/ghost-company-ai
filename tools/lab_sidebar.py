"""Test the installed sidebar in disposable Mattermost browser contexts."""

import asyncio
import re
from pathlib import Path

from playwright.async_api import expect

from tools.acceptance import require
from tools.lab_mattermost import Lab, local_site
from tools.lab_office_screen import _shot

_ROOMS = {
    "lab-office": ("開発室", "dev"),
    "town-square": ("Town Square", "town"),
    "off-topic": ("Off-Topic", "chat"),
    "labpublic": ("全体連絡", "news"),
}
_BASE = "/labteam/channels/"
_SIDE = "#SidebarContainer"
_ICON = ".gc-channel-icon"
_SENSITIVE = re.compile(
    r"!(?:approve|reject)\b|承認番号|確認番号|approval\s+(?:code|token|number)"
    r"|(?<![a-z0-9])[0-9a-f]{8,}(?![a-z0-9])|(?<!\d)\d{6}(?!\d)"
    r"|https?://|bearer\s+|(?:password|token|secret|api[_ -]?key|パスワード)\s*[:=：]"
    r"|\S+@\S+\.\w+",
    re.IGNORECASE,
)


async def prepare(mm, team):
    require(isinstance(mm, Lab) and mm.site == local_site(mm.site.removeprefix("http://")))
    require(str(mm.client.base_url).rstrip("/") == mm.site and mm.admin and mm.owner)
    require((await mm.api("/users/me"))["id"] == mm.owner)
    require((await mm.api("/teams/name/labteam"))["id"] == team)
    room = await mm.api(
        "/channels", {"team_id": team, "type": "O", "name": "lab-room", "display_name": "資料室"}
    )
    require(room["type"] == "O" and room["team_id"] == team)
    extended = await mm.api(
        "/channels",
        {
            "team_id": team,
            "type": "P",
            "name": "lab-dev",
            "display_name": "開発室・展示会の搬入手順と次回の顧客説明会に向けた準備",
        },
    )
    require(extended["type"] == "P" and extended["team_id"] == team)
    post = await mm.post("今日はどの部屋で打ち合わせですか？", channel=mm.dm)
    require(post["user_id"] == mm.owner and post["channel_id"] == mm.dm)


def _link(page, slug):
    return page.locator(f'{_SIDE} a[href="{_BASE}{slug}"]')


async def _preflight(mm, page, channel, phone):
    require(isinstance(mm, Lab) and local_site(mm.site.removeprefix("http://")) == mm.site)
    require(str(mm.client.base_url).rstrip("/") == mm.site and mm.admin and mm.owner)
    require(page.url == mm.site + _BASE + "lab-office")
    require(page.viewport_size["width"] == (390 if phone else 1440))
    require(await page.evaluate("matchMedia('(forced-colors: none)').matches"))
    owner = await mm.api("/users/me")
    require(owner["id"] == mm.owner and owner["username"] == "ceo")
    team = await mm.api("/teams/name/labteam")
    rooms = await mm.api(f"/users/me/teams/{team['id']}/channels")
    joined = {r["name"]: r for r in rooms if r["team_id"] == team["id"] and not r["delete_at"]}
    for slug, (name, _) in _ROOMS.items():
        require(slug in joined and joined[slug]["display_name"] == name)
        require(joined[slug]["type"] == ("P" if slug == "lab-office" else "O"))
    require(joined["lab-office"]["id"] == channel and joined["labpublic"]["id"] == mm.public)


async def _open(page, phone):
    link = _link(page, "lab-office")
    if not phone:
        await expect(link).to_be_in_viewport(ratio=0.9)
        await link.click(trial=True)
        return
    await page.evaluate("""async () => {
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        await Promise.all(document.getAnimations().filter(a => a instanceof CSSTransition &&
            ["transform", "left"].includes(a.transitionProperty)).map(a => a.finished.catch(() => {})));
    }""")
    if not await link.count() or not await link.evaluate("""el => {
        const r = el.getBoundingClientRect();
        return r.width > 0 && el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
    }"""):
        toggle = page.locator(
            "#navbar .navbar-toggle:visible, #sidebar-left-toggle:visible, "
            "#navbar button:has(.icon-menu):visible, #navbar .sidebar-toggle:visible, "
            "#navbar [aria-controls=sidebar-left]:visible, #navbar .navbar-back:visible"
        ).first
        if not await toggle.count():
            toggle = (
                page.locator("#navbar")
                .get_by_role(
                    "button",
                    name=re.compile(
                        r"サイドバー|チャンネル一覧|sidebar|channel list", re.IGNORECASE
                    ),
                )
                .first
            )
        await toggle.tap()
    await expect(link).to_be_in_viewport(ratio=0.9)
    await link.click(trial=True)


async def _dm(page):
    direct = page.locator(f'{_SIDE} a[href^="/labteam/messages/"]')
    await expect(direct.locator(_ICON)).to_have_count(0)
    rin = page.locator(f'{_SIDE} a[href="/labteam/messages/@rin"]')
    avatar = rin.locator("img").first
    await expect(avatar).to_be_visible()
    await expect(avatar).to_be_in_viewport()
    require(await avatar.evaluate("img => img.complete && img.naturalWidth > 0"))
    return await rin.inner_text(), await avatar.get_attribute("src")


async def _icons(page, forced):
    expected = _ROOMS.copy()
    expected["lab-room"] = ("資料室", "room")
    for slug, (name, kind) in expected.items():
        link = _link(page, slug)
        await expect(link).to_contain_text(name)
        await expect(link).to_be_in_viewport(ratio=0.9)
        icon = link.locator(_ICON)
        if forced:
            await expect(icon).to_have_count(0)
        else:
            await expect(icon).to_have_count(1)
            await expect(icon).to_have_attribute("data-kind", kind)
            await expect(icon).to_be_visible()
            await expect(icon).to_be_in_viewport()
            await expect(icon).to_have_attribute("aria-hidden", "true")
            require(
                await icon.evaluate("svg => svg.getBBox().width > 0 && svg.getBBox().height > 0")
            )
        if not forced and slug != "lab-office":
            await expect(link.locator("i.icon-globe")).to_be_hidden()
        if slug == "lab-office" or forced:
            native = link.locator("i.icon-lock-outline" if slug == "lab-office" else ".icon-globe")
            await expect(native).to_be_visible()
            await expect(native).to_be_in_viewport()
            require(
                await native.evaluate("""el => {
                for (let p = el; p; p = p.parentElement) {
                    if (+getComputedStyle(p).opacity === 0) return false;
                }
                const before = getComputedStyle(el, '::before');
                return before.content !== 'none' && before.visibility === 'visible'
                    && +before.opacity > 0;
            }""")
            )


async def _long_name(page):
    row = _link(page, "lab-dev")
    await expect(row).to_contain_text("展示会の搬入手順")
    await expect(row.locator("i.icon-lock-outline")).to_be_visible()
    await expect(row.locator("svg[data-kind=dev]")).to_be_visible()
    require(
        await row.evaluate("""el => {
        const frame = el.getBoundingClientRect();
        const lock = el.querySelector('i.icon-lock-outline').getBoundingClientRect();
        const purpose = el.querySelector('.gc-channel-icon').getBoundingClientRect();
        return lock.width > 0 && purpose.width >= 17 && lock.right <= purpose.left + 1 &&
            frame.right >= purpose.right + 40 && frame.left <= lock.left &&
            el.scrollWidth <= el.clientWidth + 1;
    }""")
    )


async def _open_options(page, phone):
    link = _link(page, "lab-dev")
    if not phone:
        await link.hover()
    button = link.locator("button.SidebarMenu_menuButton")
    await expect(button).to_be_visible()
    geometry = await button.evaluate("""el => {
        const row = el.closest('.SidebarChannel').getBoundingClientRect();
        const box = el.getBoundingClientRect();
        const label = el.closest('.SidebarLink').querySelector('.SidebarChannelLinkLabel');
        const hit = document.elementFromPoint(box.x + box.width / 2,box.y + box.height / 2);
        return [Math.round(row.right - box.right), Math.round(box.width),
            label.clientWidth, label.scrollWidth, el.contains(hit)];
    }""")
    print("Channel menu clearance, button, label, full label, hit", geometry, flush=True)
    gap, width, visible, full, hit = geometry
    require(gap >= -1 and width >= 20 and full > visible >= 40 and hit)
    if phone:
        await button.tap()
    else:
        await button.click()
    menu = page.locator('[id^="SidebarChannelMenu-MenuList-"]:visible')
    await expect(menu).to_be_visible(timeout=4000)
    await page.keyboard.press("Escape")
    await expect(menu).to_have_count(0)
    await _open(page, phone)
    require(page.url.endswith(_BASE + "lab-office"))
    await page.mouse.move(1, 1)


async def _capture(mm, page, output, phone):
    require(page.url == mm.site + _BASE + "lab-office")
    require(
        not await page.locator("input[type=password]:visible,input[type=email]:visible").count()
    )
    body = await page.locator("body").inner_text()
    values = await page.locator("input:visible,textarea:visible").evaluate_all(
        "els => els.map(el => el.value).join('\\n')"
    )
    text = body + "\n" + values
    require(not _SENSITIVE.search(text))
    require(not any(s and s in text for s in (mm.admin, mm.other, mm.token, *mm.csrf.values())))
    await _shot(page, mm, Path(output) / f"office-sidebar-{'mobile' if phone else 'desktop'}.png")


async def exercise(mm, page, channel, output, *, phone=False):
    async with asyncio.timeout(35):
        await _preflight(mm, page, channel, phone)
        if await page.locator("#gc-workspace").is_visible():
            await page.keyboard.press("Escape")
            await expect(page.locator("#gc-workspace")).to_be_hidden()
        await _open(page, phone)
        await _icons(page, False)
        await _long_name(page)
        dm = await _dm(page)
        await _capture(mm, page, output, phone)
        await _open_options(page, phone)
        if not phone:
            await page.locator("#global-header .gc-palette").click()
            dialog = page.locator("#gc-workspace[open]")
            for key in ("native", "mint", "apricot", "violet", "pastel"):
                await dialog.locator(f'[data-swatch="{key}"]').click()
                await expect(page.locator("html")).to_have_attribute("data-gc-palette", key)
                await _icons(page, key == "native")
            await page.keyboard.press("Escape")
            await expect(dialog).to_be_hidden()
        try:
            await page.emulate_media(forced_colors="active")
            require(await page.evaluate("matchMedia('(forced-colors: active)').matches"))
            await _icons(page, True)
            require(await _dm(page) == dm)
        finally:
            await page.emulate_media(forced_colors="none")
        await _icons(page, False)
        for slug in ("town-square", "lab-office"):
            link = _link(page, slug)
            await link.focus()
            await expect(link).to_be_focused()
            await page.keyboard.press("Enter")
            await page.wait_for_url(mm.site + _BASE + slug, timeout=5000)
            await _open(page, phone)
            await expect(
                page.locator(f'{_SIDE} .SidebarChannel.active a[href="{_BASE}{slug}"]')
            ).to_be_visible()
        await _icons(page, False)
        require(await _dm(page) == dm)
        print(
            "PASS channel purposes, privacy and keyboard navigation",
            page.viewport_size["width"],
            flush=True,
        )
