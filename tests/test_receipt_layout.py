"""Exercise native receipt text in a network-disabled Chromium page."""

import html
import os
from pathlib import Path

import pytest

CSS = Path(__file__).resolve().parents[1] / "src/ghostco/browser/menu.css"
TITLES = (
    "承認待ち　Dev · タクミ　修正案を作成（第1版）",
    "承認待ち　QA · ミオ　提出版の検査（第1版）",
    "承認待ち　Dev · カナカナカナカナカナ　修正案を作成（第128版）",
)


@pytest.mark.skipif(os.getenv("GHOSTCO_TEST_CHROMIUM") != "1", reason="requires Chromium")
def test_receipt_revision_stays_on_one_line():
    from playwright.sync_api import sync_playwright

    widths = range(165, 361)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=8000
        )
        try:
            page = browser.new_page(
                offline=True, service_workers="block", viewport={"width": 390, "height": 844}
            )
            page.set_default_timeout(5000)
            page.route("**/*", lambda route: route.abort())
            page.set_content(
                '<!doctype html><html lang="ja"><style>body{font:15px/1.4 sans-serif;'
                "word-break:break-all}div{margin:8px 0}</style>"
                + "".join(
                    f'<div class="post-message__text" style="width:{w}px">'
                    f'<strong class="gc-receipt-title">{html.escape(title)}</strong><br>案件</div>'
                    for w in widths
                    for title in TITLES
                )
            )
            page.add_style_tag(path=CSS)
            results = page.locator("strong").evaluate_all("""titles => titles.map(el => {
                const range = document.createRange(), node = el.firstChild;
                range.setStart(node, node.textContent.indexOf("（第"));
                range.setEnd(node, node.textContent.length);
                const boxes = [...range.getClientRects()];
                const line = parseFloat(getComputedStyle(el).lineHeight);
                return boxes.length > 0 && el.parentElement.scrollWidth <= el.parentElement.clientWidth+1
                    && boxes.every(b => Math.abs(b.top+b.bottom-boxes[0].top-boxes[0].bottom) < line);
            })""")
            assert len(results) == len(TITLES) * len(widths)
            failures = [
                (widths[n // len(TITLES)], n % len(TITLES))
                for n, ok in enumerate(results)
                if not ok
            ]
            assert not failures, failures[:8]
        finally:
            browser.close()
