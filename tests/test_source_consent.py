"""Consent must name the exact public destinations shown to the operator."""

import asyncio
import json
import re
from unittest.mock import AsyncMock, patch

import pytest

from ghostco.browser import Browser, BrowserError
from ghostco.browser.management import Panel
from ghostco.browser.visits import validate


def source(tmp_path, path):
    config = tmp_path / "browser" / "sources.json"
    config.parent.mkdir(exist_ok=True)
    config.write_text(
        json.dumps(
            {
                "manual": {
                    "start": "https://docs.python.org/3/",
                    "links": ["https://docs.python.org/3/" + path],
                }
            }
        ),
        encoding="utf8",
    )
    return config


def shown(panel):
    html = panel.form("en")
    assert "!profile public manual" in html and "https://docs.python.org/3/" in html
    return re.search('name="catalog" value="([0-9a-f]{64})"', html)[1]


async def _changed_catalog_needs_fresh_consent_before_reading(tmp_path):
    browser = Browser(tmp_path)
    engine = browser._local
    panel = Panel(engine, 8765)
    await panel.apply("key=public&op=save&share=on")
    source(tmp_path, "tutorial/index.html")
    first = shown(panel)
    assert "tutorial/index.html" in panel.form()
    with pytest.raises(BrowserError):
        validate(engine, browser.select("public manual"), True)
    await panel.apply("key=public&op=save&share=on&catalog=" + first)
    old = browser.select("public manual")
    validate(engine, old, True)
    source(tmp_path, "library/index.html")
    second = shown(panel)
    assert second != first
    with pytest.raises(BrowserError):
        await panel.apply("key=public&op=save&share=on&catalog=" + first)
    with patch.object(engine, "context") as launch:
        for item in (old, browser.select("public manual")):
            with pytest.raises(BrowserError):
                await browser.ask(item, "[1] question", AsyncMock())
        launch.assert_not_called()
    await panel.apply("key=public&op=save&share=on&catalog=" + second)
    validate(engine, browser.select("public manual"), True)
    with pytest.raises(BrowserError):
        validate(engine, old, True)


async def _invalid_sources_cannot_block_revoke(tmp_path):
    b = Browser(tmp_path)
    panel = Panel(b._local, 8765)
    file = source(tmp_path, "tutorial/index.html")
    await panel.apply("key=public&op=save&share=on&catalog=" + shown(panel))
    file.write_text("<script>broken</script>")
    html = panel.form("en")
    assert "Revoke sharing" in html and "broken" not in html
    await panel.apply("key=public&op=revoke")
    assert not b._local.policy("public").share


def test_catalog_consent(tmp_path):
    asyncio.run(_changed_catalog_needs_fresh_consent_before_reading(tmp_path))


def test_invalid_sources_do_not_block_revoke(tmp_path):
    asyncio.run(_invalid_sources_cannot_block_revoke(tmp_path))
