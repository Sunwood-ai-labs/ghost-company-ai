"""Check the actual font chosen by Chrome, including cross-language fallbacks."""

import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src/ghostco/browser"
STYLES = ("menu", "workspace", "portal", "calendar", "drive", "diagrams", "brand", "sidebar")
PAGE = """<!doctype html>
<html lang="en" class="gc-enabled"><head><style>
body {margin:0; font:14px "Open Sans",sans-serif}
button, h2, h3 {font-family:serif}
code, pre {font-family:monospace}
</style></head><body>
<p id="host">共同案件</p>
<div class="gc-bar" lang="ja"><button class="gc-command">共同案件</button></div>
<div id="gc-workspace" lang="ja">
  <h2>共同案件</h2><h3>共同案件</h3><button>共同案件</button>
  <p>共同案件</p>
  <details data-command="!repo" open><summary><code class="gc-member">!repo</code></summary></details>
  <div class="gc-drive-sheet"><pre>共同案件</pre></div>
</div>
<div id="ghostco-guide" lang="ja"><h3>共同案件</h3></div>
<article class="gc-rich gc-brief gc-repository" lang="ja">
  <p><strong>共同案件</strong></p><ul><li><span>共同案件</span></li></ul>
  <p><strong class="gc-chat-command">!repo</strong> <code>!repo</code></p>
  <div class="gc-repository-links"><a href="#">共同案件</a></div>
</article>
<article class="gc-rich" lang="ja"><pre tabindex="0"><code>!repo</code></pre></article>
</body></html>"""


@unittest.skipUnless(os.getenv("GHOSTCO_TEST_CHROMIUM") == "1", "requires offline Chromium")
class TypographyTest(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import sync_playwright

        runtime = sync_playwright().start()
        self.addCleanup(runtime.stop)
        browser = runtime.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=8000
        )
        self.addCleanup(browser.close)
        context = browser.new_context(offline=True, viewport={"width": 390, "height": 844})
        self.page = page = context.new_page()
        page.set_default_timeout(2400)
        page.set_content(PAGE)
        self.session = context.new_cdp_session(page)
        self.session.send("DOM.enable")
        self.session.send("CSS.enable")
        self.host = self.fonts("#host")
        for name in STYLES:
            page.add_style_tag(content=(ROOT / f"{name}.css").read_text("utf-8"))
        page.evaluate("document.fonts.ready.then(() => true)")

    def fonts(self, selector):
        root = self.session.send("DOM.getDocument")["root"]["nodeId"]
        node = self.session.send("DOM.querySelector", {"nodeId": root, "selector": selector})
        result = self.session.send("CSS.getPlatformFontsForNode", node)
        names = {item["familyName"] for item in result["fonts"] if item["glyphCount"]}
        self.assertTrue(names, selector)
        return names

    def test_japanese_text_uses_one_family_without_changing_the_host(self):
        self.assertEqual(self.fonts("#host"), self.host)
        # Query the text span separately. Chromium counts the list marker as a glyph.
        family = self.fonts(".gc-brief li span")
        for lang, colors in (("ja", "none"), ("en", "active")):
            self.page.emulate_media(forced_colors=colors)
            self.page.locator("[lang]:not(html)").evaluate_all(
                "(nodes,lang)=>nodes.forEach(el=>el.lang=lang)", lang
            )
            for target in (
                ".gc-brief li span",
                ".gc-command",
                "#gc-workspace h2",
                "#gc-workspace h3",
                "#gc-workspace p",
                "#gc-workspace button",
                "#ghostco-guide h3",
                ".gc-drive-sheet pre",
                ".gc-brief strong",
                ".gc-repository-links a",
            ):
                with self.subTest(target=target, language=lang):
                    self.assertEqual(self.fonts(target), family)
            self.assertEqual(self.fonts("#host"), self.host)

    def test_commands_and_identifiers_share_legible_monospace(self):
        command = self.fonts(".gc-chat-command")
        self.assertFalse({"MS Gothic", "ＭＳ ゴシック"} & command)
        for target in ("code.gc-member", ".gc-brief code", ".gc-rich pre code"):
            self.assertEqual(self.fonts(target), command, target)
        text = self.page.locator(".gc-chat-command")
        self.assertEqual(
            text.evaluate("""el=>{
              const range = document.createRange();
              range.selectNodeContents(el);
              const selection = getSelection();
              selection.removeAllRanges();
              selection.addRange(range);
              return selection.toString();
            }"""),
            "!repo",
        )
        self.assertTrue(
            text.evaluate("""el=>{
            const context = document.createElement("canvas").getContext("2d");
            context.font = "16px " + getComputedStyle(el).fontFamily;
            return context.measureText("iiii").width === context.measureText("WWWW").width;
        }""")
        )
