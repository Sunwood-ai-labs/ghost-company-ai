"""Mattermost v10.11.0 channel_intro_message and add_members_button layouts."""

import os
from pathlib import Path

import pytest

CSS = Path(__file__).resolve().parents[1] / "src/ghostco/browser/workspace.css"
GUIDE = '<button class="action-button"><img class="gc-intro-link">Team and guide</button>'
MEMBERS = '<div class="MoreThanMaxFreeUsers"><button>Add members</button></div>'
INVITE = '<div class="LessThanMaxFreeUsers"><button class="btn">Invite</button></div>'
WRAPPED = f'<div class="MoreThanMaxFreeUsersWrapper">{MEMBERS}{GUIDE}</div>'


@pytest.mark.skipif(os.getenv("GHOSTCO_TEST_CHROMIUM") != "1", reason="requires Chromium")
def test_channel_intro_actions():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=9000
        )
        page = browser.new_page()
        page.set_default_timeout(1500)
        page.set_content(
            '<!doctype html><html class="gc-enabled"><div id="channelIntro">'
            '<div class="channel-intro__actions"></div></div></html>'
        )
        page.add_style_tag(path=CSS)
        actions = page.locator(".channel-intro__actions")
        for palette, colors in (("pastel", "none"), ("native", "none"), ("native", "active")):
            page.locator("html").evaluate("(el, p) => el.dataset.gcPalette = p", palette)
            page.emulate_media(forced_colors=colors)
            for layout, standard in (
                (WRAPPED + GUIDE, "Add members"),
                (WRAPPED, "Add members"),
                (GUIDE + INVITE + GUIDE, "Invite"),
                (GUIDE + INVITE, "Invite"),
                (GUIDE, None),
            ):
                actions.evaluate(
                    """(el, html) => {
                        el.innerHTML = html + '<button class="action-button">Other</button>';
                        el.onclick = e => el.dataset.clicked = e.target.closest('button').textContent;
                    }""",
                    layout,
                )
                guide = actions.get_by_role("button", name="Team and guide")
                assert guide.count() == 1, (palette, colors, layout)
                for name in ("Team and guide", standard, "Other"):
                    if name:
                        actions.get_by_role("button", name=name, exact=True).click()
                        assert actions.get_attribute("data-clicked") == name
        browser.close()
