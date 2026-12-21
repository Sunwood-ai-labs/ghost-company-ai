"""Narrow replies keep a command together when it fits on a line."""

import os
from pathlib import Path

import pytest

STYLES = Path(__file__).resolve().parents[1] / "src/ghostco/browser"


@pytest.mark.skipif(os.getenv("GHOSTCO_TEST_CHROMIUM") != "1", reason="requires Chromium")
def test_wrapped_command_hints():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=9000
        )
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.set_default_timeout(1800)
        page.set_content(
            '<!doctype html><html class="gc-enabled" data-gc-palette="pastel">'
            '<article class="gc-rich gc-brief"><p>Notice</p>'
            '<p style="width:270px;font:16px/1.6 sans-serif">'
            '<span style="display:inline-block;width:190px">Available commands</span>'
            '<strong class="gc-chat-command">!ghost notes</strong></p></article></html>'
        )
        for sheet in ("menu.css", "diagrams.css"):
            page.add_style_tag(path=STYLES / sheet)
        command = page.locator("strong.gc-chat-command")
        for colors, zoom in (("none", 1), ("active", 2)):
            page.emulate_media(forced_colors=colors)
            page.set_viewport_size({"width": 390 * zoom, "height": 844})
            page.locator("body").evaluate("(el, z) => el.style.zoom = z", zoom)
            for text in ("!ghost notes", "!ghost remember key " + "a" * 128):
                command.evaluate("(el, t) => el.textContent = t", text)
                lines, overflow, selected = command.evaluate(
                    """el => {
                        const r = document.createRange(), p = el.parentElement;
                        r.selectNodeContents(el);
                        const s = getSelection();
                        s.removeAllRanges();
                        s.addRange(r);
                        return [r.getClientRects().length, p.scrollWidth - p.clientWidth,
                                s.toString()];
                    }"""
                )
                assert selected == text
                assert overflow <= 1
                if text == "!ghost notes":
                    assert lines == 1
                else:
                    assert lines > 1
        browser.close()
