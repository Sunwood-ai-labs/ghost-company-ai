"""Reproduce the height cap and the keyboard location observed on a short viewport."""

import os
from pathlib import Path

import pytest

CSS = Path(__file__).resolve().parents[1] / "src/ghostco/browser/diagrams.css"


@pytest.mark.skipif(os.getenv("GHOSTCO_TEST_CHROMIUM") != "1", reason="requires Chromium")
def test_only_diagrams_escape_the_collapse_overlay():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=8000
        )
        try:
            page = browser.new_page(
                offline=True,
                service_workers="block",
                viewport={"width": 640, "height": 400},
                forced_colors="active",
            )
            page.set_default_timeout(3500)
            page.route("**/*", lambda route: route.abort())
            page.set_content(
                '<!doctype html><html class="gc-enabled"><style>'
                ".post-message--collapsed{position:relative;overflow:clip}"
                ".post-message--collapsed .post-message__text-container{max-height:600px;"
                "mask-image:linear-gradient(black,transparent)}"
                ".post-collapse{position:absolute;bottom:0} .gc-rich{height:844px}"
                "button:focus,textarea:focus{outline:none!important}</style>"
                + "".join(
                    '<div class="post-message post-message--collapsed">'
                    '<div class="post-message__text-container"><article class="gc-rich">'
                    + html
                    + '</article></div><div class="post-collapse"><button>More</button></div></div>'
                    for html in (
                        "text",
                        '<figure class="gc-figure"><button>Source</button></figure>',
                    )
                )
                + '<div id="create_post"><textarea id="post_textbox"></textarea></div>'
            )
            page.add_style_tag(path=CSS)
            page.add_style_tag(path=CSS.with_name("workspace.css"))
            blocks = page.locator(".post-message")
            assert blocks.evaluate_all("es=>es.map(e=>e.offsetHeight)") == [600, 844]
            mask = "e=>getComputedStyle(e).maskImage"
            assert blocks.first.locator(".post-message__text-container").evaluate(mask) != "none"
            assert blocks.last.locator(".post-message__text-container").evaluate(mask) == "none"
            assert blocks.first.locator(".post-collapse").is_visible()
            assert not blocks.last.locator(".post-collapse").is_visible()
            page.locator("textarea").focus()
            page.keyboard.press("Shift+Tab")
            for label in ("BUTTON", "TEXTAREA"):
                assert page.evaluate(
                    """kind=>{
                    const el=document.activeElement, s=getComputedStyle(el);
                    return el.tagName===kind && el.matches(":focus-visible")
                        && s.outlineStyle==="solid" && parseInt(s.outlineWidth)>=2
                }""",
                    label,
                )
                page.keyboard.press("Tab")
            page.evaluate("""()=>{
                document.body.insertAdjacentHTML("afterbegin", `
                  <div id="SidebarContainer"><div class="mobileSidebarHeader"></div>
                  <a style="visibility:visible" href="#link">Hidden channel</a></div>
                  <div id="navbar"><button class="navbar-toggle">
                  <svg><path fill="white" d="M0 0h5v5z"/></svg>Menu</button></div>`);
            }""")
            drawer = page.locator("#SidebarContainer")
            toggle = page.locator("#navbar button")
            toggle.focus()
            page.keyboard.press("Shift+Tab")
            assert not drawer.locator("a").evaluate("e=>document.activeElement===e")
            assert toggle.evaluate(
                "b=>getComputedStyle(b.querySelector('path')).fill===getComputedStyle(b).color"
            )
            drawer.evaluate("e=>e.classList.add('move--right')")
            toggle.focus()
            page.keyboard.press("Shift+Tab")
            assert drawer.locator("a").evaluate("e=>document.activeElement===e")
            drawer.evaluate("e=>e.classList.remove('move--right')")
            page.set_viewport_size({"width": 1280, "height": 800})
            assert drawer.is_visible()
            page.locator("figure").evaluate("e=>e.remove()")
            assert blocks.last.locator(".post-collapse").is_visible()
        finally:
            browser.close()
