import asyncio
from unittest.mock import patch

import pytest

from ghostco import briefs
from ghostco.browser import Browser, BrowserError
from ghostco.browser.engine import Observation


def test_large_menu_fits_in_both_locales_with_the_same_numbers():
    paths = {i: "/manual/" + "a" * 130 + f"/example_{i}.html" for i in range(1, 13)}
    menu = briefs.page_links("p" * 24, paths)
    for body in (menu.ja, menu.en):
        assert len(body) <= 600
        assert "`!ask [1]`" in body
        for i in paths:
            assert f"[{i}] " in body and f"example_{i}.html" in body
    assert menu.layout == "help" and not menu.document


def test_numbers_are_stable_when_links_disappear():
    menu = briefs.page_links("manual", {3: "/whatsnew/index.html"})
    for body in (menu.ja, menu.en):
        assert "[1]" not in body
        assert "`!ask [3]`" in body
    empty = briefs.page_links("manual", {})
    assert "`!ask`" in empty.ja and "`!ask`" in empty.en


def test_changed_catalog_suppresses_the_pending_answer(tmp_path):
    browser = Browser(tmp_path)
    root = tmp_path / "browser"
    root.mkdir(exist_ok=True)
    file = root / "sources.json"
    file.write_text('{"manual":{"start":"https://docs.python.org/3/"}}')
    browser._local.save("public", "", True)
    selected = browser.select("public manual")

    async def answer(question, body):
        assert body == "Before the change"
        file.write_text('{"manual":{"start":"https://docs.python.org/ja/3/"}}')
        return "Stale answer"

    with (
        patch(
            "ghostco.browser.visits.visit",
            return_value=Observation("docs.python.org/3/", "Manual", "Before the change"),
        ),
        pytest.raises(BrowserError),
    ):
        asyncio.run(browser.ask(selected, "Question", answer))
