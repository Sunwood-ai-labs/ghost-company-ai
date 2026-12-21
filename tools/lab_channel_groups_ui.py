"""Check native Mattermost categories on an authenticated disposable desktop."""

import re
from urllib.parse import urlsplit

from playwright.async_api import expect

from tools.acceptance import require
from tools.lab_mattermost import local_site
from tools.lab_sidebar import _SENSITIVE

_COMMON = (("town-square", "会社案内"), ("labpublic", "全体連絡"), ("off-topic", "雑談"))
_PRIVATE = re.compile(
    r"部署内限定|Private reference\s*[:：]|\b(?:Apricot|Cobalt|Iris|Fern)\b", re.IGNORECASE
)
_HEADER = ".SidebarChannelGroupHeader_groupButton"
_LINK = ".SidebarChannel a.SidebarLink"
_BASE = "/labteam/channels/"


async def _rows(group, expected, *, private):
    links = group.locator(_LINK)
    await expect(links).to_have_count(len(expected))
    for index, (slug, title) in enumerate(expected):
        link = links.nth(index)
        await expect(link).to_have_attribute("href", _BASE + slug)
        await expect(link.locator(".SidebarChannelLinkLabel")).to_have_text(title)
        await expect(link).to_be_in_viewport(ratio=0.9)
        if private:
            await expect(link.locator("i.icon-lock-outline")).to_be_visible()


async def _capture(page, sidebar, path):
    # Limit evidence to the sidebar. Never capture a post, draft or Drive preview.
    text = await page.locator("body").inner_text()
    values = await page.locator("input:visible, textarea:visible").evaluate_all(
        "els => els.map(el => el.value).join('\\n')"
    )
    require(
        not await page.locator("input[type=password]:visible,input[type=email]:visible").count()
    )
    require(not _SENSITIVE.search(text + "\n" + values))
    require(not _PRIVATE.search(text + "\n" + values))
    await sidebar.screenshot(path=path, timeout=7000, scale="device")


async def exercise(page, rooms, output, *, member=False):
    """Check both sides of a native collapse and leave the department list open."""
    site = local_site(urlsplit(page.url).netloc)
    active = rooms["ops" if member else "sales"]["name"]
    url = site + _BASE + active
    require(page.url == url)
    names = ("Company-wide", "Departments", "Projects") if member else ("全社", "部署", "共同案件")
    keys = ("dev", "ops") if member else ("sales", "dev", "qa", "ops")
    departments = [(rooms[key]["name"], rooms[key]["display_name"]) for key in keys]
    project = [(rooms["hinata"]["name"], "共同案件 HINATA")]
    sidebar = page.locator("#SidebarContainer")
    groups = [
        sidebar.locator(".SidebarChannelGroup").filter(
            has=page.locator(f'{_HEADER}[aria-label="{name}"]')
        )
        for name in names
    ]
    common, middle, projects = groups
    toggle = middle.locator(_HEADER)

    async def check_groups(expanded):
        positions = []
        for name, group in zip(names, groups, strict=True):
            button = group.locator(_HEADER)
            await expect(button.locator(".SidebarChannelGroupHeader_text")).to_have_text(name)
            await expect(button).to_be_visible()
            header = group.locator(".SidebarChannelGroupHeader")
            await expect(header).to_have_css("background-image", re.compile(r"^linear-gradient\("))
            require(
                await header.evaluate("el => getComputedStyle(el).backgroundSize.endsWith(' 1px')")
            )
            state = "true" if expanded or group is not middle else "false"
            await expect(button).to_have_attribute("aria-expanded", state)
            positions.append(await button.evaluate("el => el.getBoundingClientRect().top"))
        require(positions[0] < positions[1] < positions[2])
        await _rows(common, _COMMON, private=False)
        await _rows(projects, project, private=True)
        if expanded:
            await _rows(middle, departments, private=True)
        if member:
            for key in ("sales", "qa"):
                slug = rooms[key]["name"]
                await expect(sidebar.locator(f'a[href="{_BASE}{slug}"]')).to_have_count(0)
        require(page.url == url)

    await check_groups(True)
    # Mattermost keeps the current channel and unread channels when collapsed.
    hidden = await middle.locator(
        ".SidebarChannel:not(.active):not(.unread) a.SidebarLink"
    ).evaluate_all("links => links.map(link => link.getAttribute('href'))")
    await toggle.click()
    await check_groups(False)
    await expect(middle.locator(f'a[href="{_BASE}{active}"]')).to_be_visible()
    for href in hidden:
        await expect(middle.locator(f'a[href="{href}"]')).to_be_hidden()
    await toggle.click()
    await page.mouse.move(1, 1)
    await check_groups(True)
    if output is not None:
        filename = "office-groups-member.png" if member else "office-groups.png"
        await _capture(page, sidebar, output / filename)
