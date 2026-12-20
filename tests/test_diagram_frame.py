"""Render the exact packaged frame under a null origin in offline Chromium."""

import io
import os
import re
import tarfile
import unittest

from ghostco.plugin import ID, bundle, diagram_frame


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
                parent = "https://chat.invalid/team/channels/development"
                with tarfile.open(fileobj=io.BytesIO(bundle()), mode="r:gz") as archive:
                    names = archive.getnames()
                    frame_name = next((n for n in names if n.endswith(".html")), None)
                    frame_data = archive.extractfile(frame_name).read() if frame_name else None
                frame_url = (
                    "https://chat.invalid/static/plugins/"
                    + ID
                    + "/"
                    + str(frame_name).split("/")[-1]
                )

                async def route_request(route):
                    if route.request.url == parent:
                        await route.fulfill(
                            content_type="text/html",
                            headers={
                                "Content-Security-Policy": "script-src 'self' cdn.rudderlabs.com"
                            },
                            body='<iframe sandbox="allow-scripts"></iframe>',
                        )
                    elif frame_data and route.request.url == frame_url:
                        await route.fulfill(content_type="text/html", body=frame_data)
                    else:
                        external.append(route.request.resource_type)
                        await route.abort()

                await page.route("**/*", route_request)
                blocked = []
                page.on(
                    "console",
                    lambda msg: (
                        blocked.append(msg.type)
                        if "script-src" in msg.text and "inline" in msg.text.lower()
                        else None
                    ),
                )
                await page.goto(parent)
                # srcdoc inherits the parent policy. A hash internal to the frame cannot authorize it.
                await page.evaluate(
                    "v => document.querySelector('iframe').srcdoc = v", diagram_frame().decode()
                )
                await page.frame_locator("iframe").locator("body").wait_for(state="attached")
                self.assertGreaterEqual(
                    len(blocked), 1, "old srcdoc must reproduce the CSP failure"
                )
                self.assertIsNotNone(
                    frame_data, "the plugin needs a separate diagram document under the Web App CSP"
                )
                self.assertRegex(
                    frame_name, re.escape(ID) + r"/webapp/dist/diagram-[a-f0-9]{24}[.]html$"
                )
                self.assertEqual(frame_data, diagram_frame())
                await page.evaluate("""() => {
                    window.received = [];
                    window.addEventListener("message", event => {
                        if (event.source === document.querySelector("iframe").contentWindow) {
                            window.received.push([event.data.type, event.origin]);
                            document.body.dataset.result = event.data.type;
                        }
                    });
                }""")
                frame = page.frame_locator("iframe")
                for source, label in [
                    ("flowchart LR\nA[Research] --> B[QA]", "Research"),
                    ("sequenceDiagram\nAlice->>Bob: Review", "Review"),
                    (
                        "flowchart LR\nA[Discover] --> B[Implement] --> C[Review] --> D[Deliver]",
                        "Deliver",
                    ),
                    ("invalid", ""),
                ]:
                    with self.subTest(source):
                        await page.evaluate(
                            """html => {
                            window.received = [];
                            delete document.body.dataset.result;
                            // Each post has its own WindowProxy. A late resize from its
                            // neighbour must never count as the next render result.
                            const el = document.createElement("iframe");
                            el.setAttribute("sandbox", "allow-scripts");
                            el.src = html;
                            document.querySelector("iframe").replaceWith(el);
                        }""",
                            frame_url,
                        )
                        await page.locator("body[data-result=gc-ready]").wait_for(state="attached")
                        await page.evaluate(
                            """msg => {
                            document.querySelector("iframe").contentWindow.postMessage(msg, "*");
                        }""",
                            source,
                        )
                        await page.locator(
                            "body:is([data-result=gc-drawn],[data-result=gc-invalid])"
                        ).wait_for(state="attached")
                        if label == "Deliver":
                            picture = frame.locator("svg").first
                            measure = "s=>s.getBoundingClientRect().right <= document.documentElement.clientWidth+1"
                            self.assertTrue(await picture.evaluate(measure))
                            await frame.get_by_role("button", name="拡大").click()
                            self.assertFalse(await picture.evaluate(measure))
                            await frame.get_by_role("button", name="全体表示").click()
                            self.assertTrue(await picture.evaluate(measure))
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
