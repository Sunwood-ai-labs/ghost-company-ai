"""Render the CEO, coordinator and three team members to local PNG files."""

import asyncio
import base64
import os
import sys
from importlib.resources import files
from pathlib import Path
from xml.etree import ElementTree


def _symbols():
    svg = files("ghostco.browser").joinpath("ghost-company.svg").read_text(encoding="utf-8")
    # Reuse the shipped symbol and fills so the roster matches the management panel.
    root = ElementTree.fromstring(svg)
    colors = [shape.attrib["color"] for shape in root.findall("{*}use")]
    defs = svg[svg.index("<defs>") : svg.index("</defs>") + len("</defs>")]
    mark = svg[svg.index("<use ") : svg.index("</svg>")]
    yield "coordinator", "-6 -22 160 160", defs + mark
    # Keep the three points and the hem inside Mattermost's circular crop.
    yield (
        "ceo",
        "-22 -38 144 144",
        defs
        + """
        <use href="#body" color="#FFF1CD"/>
        <g id="ceo-crown" stroke="#161630" stroke-width="4" stroke-linejoin="round">
          <path fill="#FFD35F" d="M25 13 18 -17 38 -7 50 -28 62 -7 82 -17 75 13Z"/>
          <path fill="#FF976E" stroke-width="2.5" d="M50 -9 56 -2 50 5 44 -2Z"/>
        </g>
        <path d="M43 57Q50 64 57 57" fill="none" stroke="#161630" stroke-width="4"
              stroke-linecap="round"/>
        <path d="M24 52h5m42 0h5" stroke="#FFAB8F" stroke-width="6" stroke-linecap="round"/>
    """,
    )
    for role, color in zip(
        ("research", "dev", "qa"), (colors[0], colors[1], colors[3]), strict=True
    ):
        yield role, "-22 -23 144 144", defs + f'<use href="#body" color="{color}"/>'


def badges() -> dict[str, str]:
    """Use the same artwork in the request picker and the exported profiles."""
    icons = {}
    for role, view, content in _symbols():
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="{view}">'
            f'<rect x="-40" y="-40" width="240" height="240" fill="#161630"/>{content}</svg>'
        )
        icons[role] = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
    return icons


async def render() -> dict[str, bytes]:
    try:
        from playwright.async_api import Error, async_playwright
    except ImportError:
        raise RuntimeError("画像の出力には Playwright と Chromium を導入してください。") from None
    channel = os.getenv("GHOSTCO_BROWSER_CHANNEL") or None
    if channel not in (None, "chrome", "chromium"):
        raise ValueError("ブラウザ名を確認してください。")
    try:
        async with asyncio.timeout(40), async_playwright() as pw:
            browser = await pw.chromium.launch(
                channel=channel, chromium_sandbox=sys.platform == "linux", timeout=15000
            )
            try:
                page = await browser.new_page(
                    viewport={"width": 256, "height": 256}, offline=True, service_workers="block"
                )
                images = {}
                for role, view, content in _symbols():
                    await page.set_content(
                        "<!doctype html><meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
                        '<body style="margin:0;background:#161630">'
                        f'<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="{view}">{content}</svg>',
                        timeout=3000,
                    )
                    images[role] = await page.screenshot(type="png", timeout=3000)
                if len(set(images.values())) != 5:
                    raise RuntimeError("アイコンの描画を確認できませんでした。")
                return images
            finally:
                await browser.close()
    except (TimeoutError, Error):
        raise RuntimeError(
            "アイコンの描画に失敗しました。Chromium の導入を確認してください。"
        ) from None


async def export(output: Path):
    if output.exists() or output.is_symlink():
        raise ValueError("既存のファイルを保護するため、新しいディレクトリを指定してください。")
    images = await render()
    output.mkdir(mode=0o700)
    for role, data in images.items():
        with (output / (role + ".png")).open("xb") as stream:
            stream.write(data)
