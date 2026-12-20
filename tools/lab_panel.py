"""Check both sharing-panel languages in a fresh local browser profile."""

import argparse
import asyncio
import datetime
import hashlib
import json
import struct
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

from ghostco.browser.engine import Engine
from ghostco.browser.management import Panel


async def check(output: Path):
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as home:
        panel = Panel(Engine(Path(home)), 1)
        server = await asyncio.start_server(panel.handle, "127.0.0.1", 0, limit=8192)
        panel.host = "127.0.0.1:" + str(server.sockets[0].getsockname()[1])
        async with server, async_playwright() as pw:
            browser = await pw.chromium.launch(timeout=12000)
            try:
                context = await browser.new_context(
                    device_scale_factor=2,
                    http_credentials={"username": "admin", "password": panel.password},
                    locale="en-US",
                    service_workers="block",
                )
                page = await context.new_page()
                page.set_default_timeout(4500)
                origin = "http://" + panel.host

                async def isolated(route):
                    if route.request.url.startswith(origin + "/"):
                        await route.continue_()
                    else:
                        await route.abort()

                await context.route("**/*", isolated)
                manifest = []
                for width, height in [(1200, 880), (390, 844), (320, 650)]:
                    await page.set_viewport_size({"width": width, "height": height})
                    response = await page.goto(origin + "/")
                    assert response.status == 200
                    assert await page.locator("html").get_attribute("lang") == "en"
                    for lang in ("ja", "en"):
                        async with page.expect_navigation():
                            await page.locator(f'a[hreflang="{lang}"]').click()
                        assert await page.locator("html").get_attribute("lang") == lang
                        assert await page.locator("form").count() == 3
                        share = page.locator("input[name=share]").last
                        assert not await share.is_checked()
                        assert await page.evaluate("document.documentElement.scrollWidth") <= width
                        file = output / f"panel-{lang}-{width}.png"
                        await page.screenshot(path=file, full_page=True)
                        data = file.read_bytes()
                        manifest.append(
                            {
                                "path": file.name,
                                "captured": datetime.datetime.now(datetime.UTC).isoformat(),
                                "app": "Ghost Company Chromium " + browser.version,
                                "width": width,
                                "language": lang,
                                "stage": "Local panel with synthetic home before sharing",
                                "story": "Choose a language, share the public page and revoke access.",
                                "pixels": struct.unpack(">II", data[16:24]),
                                "sha256": hashlib.sha256(data).hexdigest(),
                            }
                        )
                        await share.check()
                        for op in ("save", "revoke"):
                            async with page.expect_navigation():
                                await page.locator(f"form button[value={op}]").last.click()
                            assert await page.locator("html").get_attribute("lang") == lang
                            assert panel.engine.policy("public").share == (op == "save")
                            assert await share.is_checked() == (op == "save")
                        print("PASS panel", lang, width, "width, save, revoke")
                (output / "manifest.json").write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf8"
                )
            finally:
                await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    asyncio.run(asyncio.wait_for(check(parser.parse_args().output), 45))
