"""The sidebar tip can appear above the first-run welcome link on a fresh server."""

import asyncio
import os

import pytest


@pytest.mark.skipif(os.getenv("GHOSTCO_TEST_CHROMIUM") != "1", reason="requires Chromium")
def test_frontmost_tour_precedes_welcome():
    from playwright.async_api import async_playwright

    from tools.journey_ui import walkthrough

    async def run():
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=9000
            )
            try:
                for touch in (False, True):
                    page = await browser.new_page(has_touch=touch, offline=True)
                    page.set_default_timeout(2000)
                    await page.set_content(
                        """<!doctype html>
                        <style>.tour-tip__backdrop { position:fixed; inset:0; background:#1116 }
                        .tour-tip__box { position:fixed; top:125px }</style>
                        <a href="#" onclick="seen.push('welcome'); this.remove()">No thanks, I’ll figure it out myself</a>
                        <div id="tour"><div class="tour-tip__backdrop"></div>
                        <div class="tour-tip__box"><button onclick="seen.push('tip');document.querySelector('#tour').remove()">"""
                        + ("了解" if touch else "Got it")
                        + """</button></div></div><script>const seen=[]</script>"""
                    )
                    await walkthrough(page, touch=touch)
                    assert await page.evaluate("seen") == ["tip", "welcome"]
                    await page.close()
            finally:
                await browser.close()

    asyncio.run(run())
