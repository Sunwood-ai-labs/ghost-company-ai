"""Exercise the generated MV3 extension in a disposable, offline Chromium profile."""

import base64
import os
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import Route, sync_playwright

from ghostco.theme import create

SITE = "https://chat.example.test:8443/mm/"
HTML = """<!doctype html>
<style>section {overflow:auto;height:180px} article {height:500px}</style>
<section id="postListScrollContainer" class="post-list__dynamic"><article></article></section>
<section id="threadViewerScrollContainer" class="post-list__dynamic--RHS"><article></article></section>
<aside class="post-list__dynamic">Outside</aside>"""
CASES = {
    SITE: True,
    SITE + "team/channels/general?test=1": True,
    "https://other.example.test:8443/mm/team": False,
    "https://chat.example.test:9443/mm/team": False,
    "https://chat.example.test/mm/team": False,
    "https://chat.example.test:8443/other/team": False,
    "https://chat.example.test:8443/mm-extra/team": False,
    "http://chat.example.test:8443/mm/team": False,
}


def intercept(route: Route) -> None:
    request = route.request
    if request.resource_type == "document" and request.url in CASES:
        route.fulfill(content_type="text/html", body=HTML)
    else:
        route.abort()


MEASURE = r"""async () => {
    const rows = [];
    for (const node of document.querySelectorAll('section, aside')) {
        const style = getComputedStyle(node);
        const bg = style.backgroundImage;
        if (bg === 'none') {
            rows.push(null);
            continue;
        }
        const match = bg.match(/url\("(data:image\/png;base64,[A-Za-z0-9+/=]+)"\)/);
        if (!match) throw Error('Unexpected background on ' + node.tagName);
        const image = new Image();
        image.src = match[1];
        await image.decode();
        rows.push([style.backgroundSize, image.naturalWidth, image.naturalHeight,
                   match[1].split(',')[1]]);
    }
    return [innerWidth, matchMedia('(forced-colors: active)').matches, rows];
}"""


def run() -> None:
    if "LOCALAPPDATA" in os.environ:
        browsers = Path(os.environ["LOCALAPPDATA"]) / "ghost-company-lab" / "browsers"
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(browsers))
    tile = files("ghostco.browser").joinpath("ghost-office.png").read_bytes()
    encoded = base64.b64encode(tile).decode("ascii")
    with TemporaryDirectory(prefix="ghost-theme-") as folder, sync_playwright() as pw:
        root = Path(folder)
        extension = root / "extension"
        create(SITE, extension)
        context = pw.chromium.launch_persistent_context(
            root / "profile",
            channel="chromium",
            headless=True,
            service_workers="block",
            timeout=10000,
            args=[
                f"--disable-extensions-except={extension}",
                f"--load-extension={extension}",
                "--disable-background-networking",
                "--host-resolver-rules=MAP * ~NOTFOUND",
            ],
        )
        try:
            context.set_default_timeout(3000)
            context.route("**/*", intercept)
            page = context.new_page()
            print("Chromium", context.browser.version)
            for width, forced in [(1280, False), (390, False), (390, True)]:
                page.set_viewport_size({"width": width, "height": 844})
                page.emulate_media(forced_colors="active" if forced else "none")
                for url, scoped in CASES.items():
                    page.goto(url)
                    actual_width, active, rows = page.evaluate(MEASURE)
                    if (actual_width, active) != (width, forced) or len(rows) != 3:
                        raise AssertionError((url, actual_width, active, len(rows)))
                    for index, size in enumerate((472, 356, None)):
                        row = rows[index]
                        if scoped and not forced and size:
                            valid = (
                                row
                                and row[0] == f"100% 100%, {size}px auto"
                                and min(row[1:3]) > 0
                                and row[3] == encoded
                            )
                        else:
                            valid = row is None
                        if not valid:
                            raise AssertionError((url, width, forced, index, row and row[:3]))
                    print(width, forced, url, [row and row[:3] for row in rows])
        finally:
            context.close()


if __name__ == "__main__":
    run()
