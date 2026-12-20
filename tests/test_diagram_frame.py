"""Render the exact packaged frame under a null origin in offline Chromium."""

import os
import unittest

from ghostco.plugin import diagram_frame


@unittest.skipUnless(os.getenv("GHOSTCO_TEST_CHROMIUM") == "1", "opt-in Chromium")
class DiagramFrames(unittest.IsolatedAsyncioTestCase):
    async def test_isolated_frame(self):
        from playwright.async_api import async_playwright

        external = []
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                channel=os.getenv("GHOSTCO_BROWSER_CHANNEL"), timeout=12000
            )
            try:
                context = await browser.new_context(offline=True)
                page = await context.new_page()
                page.set_default_timeout(8000)
                page.on("request", lambda req: external.append(req.resource_type))
                await page.set_content('<iframe sandbox="allow-scripts"></iframe>')
                await page.evaluate("""() => {
                    window.received = [];
                    window.addEventListener("message", event => {
                        if (event.source === document.querySelector("iframe").contentWindow) {
                            window.received.push([event.data.type, event.origin]);
                        }
                    });
                }""")
                frame = page.frame_locator("iframe")
                for source, label in [
                    ("flowchart LR\nA[Research] --> B[QA]", "Research"),
                    ("sequenceDiagram\nAlice->>Bob: Review", "Review"),
                    ("invalid", ""),
                ]:
                    with self.subTest(source):
                        await page.evaluate(
                            """html => {
                            window.received = [];
                            document.querySelector("iframe").srcdoc = html;
                        }""",
                            diagram_frame().decode(),
                        )
                        await page.wait_for_function("received.some(([type]) => type==='gc-ready')")
                        await page.evaluate(
                            """msg => {
                            document.querySelector("iframe").contentWindow.postMessage(msg, "*");
                        }""",
                            source,
                        )
                        await page.wait_for_function("received.length > 1")
                        events = await page.evaluate("received")
                        self.assertTrue(all(o == "null" for _, o in events))
                        self.assertEqual(events[1][0], "gc-drawn" if label else "gc-invalid")
                        if label:
                            await frame.locator("svg").first.wait_for()
                            self.assertIn(label, await frame.locator("svg").first.text_content())
                        else:
                            self.assertEqual(await frame.locator("svg").count(), 0)
                self.assertEqual(external, [])
            finally:
                await browser.close()
