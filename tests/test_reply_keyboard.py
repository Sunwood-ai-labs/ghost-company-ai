"""Keyboard checks for the short viewport used by the 200% Mattermost journey."""

import asyncio
import os
from pathlib import Path

import pytest

ASSETS = Path(__file__).resolve().parents[1] / "src/ghostco/browser"


@pytest.mark.skipif(os.getenv("GHOSTCO_TEST_CHROMIUM") != "1", reason="requires Chromium")
@pytest.mark.parametrize("permalink", [False, True])
def test_keyboard_across_a_short_thread(permalink):
    asyncio.run(_thread(permalink))


async def _thread(permalink):
    from playwright.async_api import async_playwright, expect

    from tools.lab_briefs import _enter_thread

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=8000
        )
        try:
            page = await browser.new_page(
                offline=True,
                service_workers="block",
                viewport={"width": 640, "height": 400},
                forced_colors="active",
            )
            page.set_default_timeout(2500)
            await page.route("**/*", lambda route: route.abort())
            await page.set_content("""<!doctype html><html lang="en"><style>
                * { box-sizing:border-box } body { margin:0 }
                header {height:106px} section {height:195px;overflow:auto}
                footer {height:99px} .gc-rich {padding:96px 24px}
                </style><div id="rhsContainer">
                <header><button>Guide</button></header>
                <section id="threadViewerScrollContainer"><article class="gc-rich"></article>
                <button id="after">Show source</button></section>
                <footer><button id="format">Format message</button></footer>
                </div><nav></nav>""")
            await page.add_style_tag(path=ASSETS / "diagrams.css")
            await page.add_script_tag(path=ASSETS / "rich.js")
            await page.evaluate("""() => {
                function h(tag, attributes, ...children) {
                    const element = document.createElement(tag);
                    if (attributes.onFocus) {
                        element.tabIndex = attributes.tabIndex;
                        element.setAttribute('role', attributes.role);
                        element.addEventListener('focus', attributes.onFocus);
                    }
                    element.append(...children);
                    return element;
                }
                const fence = String.fromCharCode(96).repeat(3);
                const input = fence + '\\n' + '  x'.repeat(240) + '\\n\\n' + ' next\\n'.repeat(28) + fence;
                document.querySelector('article').append(...renderRichText(h, input));
                // A long channel sidebar follows the panel in DOM order.
                for (let i=0; i<44; i++) document.querySelector('nav').append(h('button',{},'Channel'));
            }""")
            block = page.locator("pre")
            more = page.locator("#showMoreButton")
            # Only keys to navigate. Start from both the heading and the toolbar.
            await page.keyboard.press("Tab")
            await _enter_thread(page, block, more)
            await expect(block).to_be_focused()
            await page.keyboard.press("Tab")
            await expect(page.locator("#after")).to_be_focused()
            await page.keyboard.press("Tab")
            await expect(page.locator("#format")).to_be_focused()
            if permalink:
                # The first Shift+Tab on a highlighted permalink returns focus
                # to the post itself on keyup, after the normal Tab movement.
                await page.evaluate("""() => {
                    const section = document.querySelector('section');
                    const post = document.createElement('div');
                    post.className = 'a11y__section post';
                    post.tabIndex = -1;
                    post.append(...section.children);
                    section.append(post);
                    document.addEventListener('keyup', function jump(event) {
                        if (event.key !== 'Tab' || !event.shiftKey) return;
                        document.removeEventListener('keyup', jump);
                        post.focus();
                    });
                }""")
            await _enter_thread(page, block, more)
            await expect(block).to_be_focused()
            assert await block.evaluate("""e => {
                const r=e.getBoundingClientRect(), frame=document.querySelector('section').getBoundingClientRect();
                return r.top >= frame.top && r.bottom <= frame.bottom && e.matches(':focus-visible') &&
                    e.scrollHeight > e.clientHeight && e.scrollWidth > e.clientWidth;
            }""")
            # Mattermost's document-level navigation handles Up/Down during F6 navigation.
            await page.evaluate("""() => {
                window.hostArrows = [];
                document.addEventListener('keydown', event => {
                    if (!['ArrowUp', 'ArrowDown'].includes(event.key)) return;
                    window.hostArrows.push(event.key);
                    event.preventDefault();
                }, true);
                window.addEventListener('keydown', keepCodeArrows, true);
            }""")
            await expect(block).to_have_attribute("role", "region")
            await page.keyboard.press("ArrowRight")
            await page.wait_for_function("document.activeElement.scrollLeft > 0")
            await page.keyboard.press("ArrowDown")
            assert await page.evaluate("window.hostArrows") == []
            await page.wait_for_function("document.activeElement.scrollTop > 0")
            await expect(block).to_be_focused()
            await page.keyboard.press("Shift+ArrowDown")
            await page.keyboard.press("Tab")
            await expect(page.locator("#after")).to_be_focused()
            await page.keyboard.press("ArrowUp")
            assert await page.evaluate("window.hostArrows") == ["ArrowDown", "ArrowUp"]
            await page.keyboard.press("Shift+Tab")
            await expect(block).to_be_focused()
            await block.evaluate("e => e.style.maxHeight = 'none'")
            await page.keyboard.press("ArrowDown")
            assert await page.evaluate("window.hostArrows") == ["ArrowDown", "ArrowUp", "ArrowDown"]
        finally:
            await browser.close()
