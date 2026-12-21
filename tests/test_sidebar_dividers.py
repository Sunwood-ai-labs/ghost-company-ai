"""Offline fixture for Mattermost v10.11.0 sidebar_category_header.tsx."""

import os
import unittest
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "src/ghostco/browser/sidebar.css"
FIXTURE = """
<!doctype html><html data-gc-palette="mint"><head>
<style>
.SidebarChannelGroupHeader {display:flex; align-items:center; width:224px; height:32px;
    background-color:white; color:#13443e}
.SidebarChannelGroupHeader_groupButton {flex:1; height:28px}
</style></head><body>
<div id="SidebarContainer" data-gc-groups><div class="SidebarChannelGroup">
  <div class="SidebarChannelGroupHeader">
    <button class="SidebarChannelGroupHeader_groupButton" aria-label="共同案件"
        aria-expanded="true" onclick="this.setAttribute('aria-expanded','false')">
      <i class="icon icon-chevron-down"></i>
      <div class="SidebarChannelGroupHeader_text" tabindex="-1">共同案件</div>
    </button>
    <button class="SidebarChannelGroupHeader_addButton" aria-label="追加">+</button>
  </div>
</div></div></body></html>
"""


@unittest.skipUnless(os.getenv("GHOSTCO_TEST_CHROMIUM") == "1", "requires offline Chromium")
class SidebarDividersTest(unittest.TestCase):
    def test_native_category_divider(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=8000
            )
            context = browser.new_context(offline=True, service_workers="block")
            context.route("**/*", lambda route: route.abort())
            page = context.new_page()
            page.set_default_timeout(2000)
            page.set_content(FIXTURE)
            header = page.locator(".SidebarChannelGroupHeader")
            trigger = page.get_by_role("button", name="共同案件")
            label = page.locator(".SidebarChannelGroupHeader_text")
            add = page.get_by_role("button", name="追加")
            elements = (header, trigger, label, add)
            boxes = [item.bounding_box() for item in elements]
            strip = {**boxes[0], "height": 1}
            baseline = page.screenshot(clip=strip)
            page.add_style_tag(content=CSS.read_text(encoding="utf-8"))
            for palette in ("pastel", "apricot", "violet", "mint"):
                page.evaluate("p => document.documentElement.dataset.gcPalette = p", palette)
                self.assertNotEqual(page.screenshot(clip=strip), baseline, palette)
                self.assertEqual([item.bounding_box() for item in elements], boxes)
            page.keyboard.press("Tab")
            self.assertTrue(trigger.evaluate("el => el.matches(':focus-visible')"))
            self.assertTrue(label.is_visible())
            label.click()
            self.assertEqual(trigger.get_attribute("aria-expanded"), "false")
            add.click(trial=True)

            sidebar = page.locator("#SidebarContainer")
            sidebar.evaluate("el => el.removeAttribute('data-gc-groups')")
            self.assertEqual(page.screenshot(clip=strip), baseline)
            sidebar.evaluate("el => el.setAttribute('data-gc-groups', '')")
            page.evaluate("document.documentElement.dataset.gcPalette = 'native'")
            self.assertEqual(page.screenshot(clip=strip), baseline)
            page.evaluate("document.documentElement.dataset.gcPalette = 'mint'")
            page.emulate_media(forced_colors="active")
            self.assertEqual(header.evaluate("el => getComputedStyle(el).backgroundImage"), "none")
            browser.close()
