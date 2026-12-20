"""Issue 19: public client contract and local permission boundaries."""

import asyncio
import csv
from pathlib import Path
from unittest.mock import patch

import pytest

from ghostco.browser import BrowserError, broker
from ghostco.browser.engine import Engine
from ghostco.cli import parser

DOCS = Path(__file__).resolve().parents[1] / "docs"


def test_client_inventory_tracks_issue_and_independent_entry_points():
    expected = {}
    for source in (DOCS / "tracking").glob("*.csv"):
        with source.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row.get("task") not in {"CLIENT", "SCOPE"}:
                    continue
                if "issue" in row:
                    assert row["issue"] == "19"
                    expected[row["task"]] = row["state"]
                else:
                    expected[row["id"]] = row["status"]

    entries = {}
    for line in (DOCS / "clients.md").read_text(encoding="utf-8").splitlines():
        if not line.startswith("| ") or line.startswith("| ID "):
            continue
        key, surface, status, limit, owner, check = map(str.strip, line.strip("|").split("|"))
        assert key not in entries, key
        assert all((surface, status, limit, owner, check)), key
        entries[key] = status

    assert {"CLIENT", "SCOPE", "GB-65", "UI-13", "UI-19", "M3-72"} <= expected.keys()
    assert expected.items() <= entries.items()
    assert {"ROOM", "DM", "PC", "MENU", "WEB", "FILES", "BROWSER", "A11Y"} <= entries.keys()
    for key in ("PUSH", "TAP"):
        assert entries[key] == "未検証"


@pytest.mark.parametrize(
    "argv",
    [
        ["terminal", "--command", "example"],
        ["device", "control"],
        ["panel", "--share", "work"],
        ["review", "sample", "change", "--execute"],
    ],
)
def test_cli_rejects_client_privilege_shortcuts(argv):
    with pytest.raises(SystemExit) as error:
        parser().parse_args(argv)
    assert error.value.code == 2


def test_broker_selection_cannot_transfer_or_restore_consent(tmp_path):
    engine = Engine(tmp_path)

    def request(op, key, revision=""):
        return asyncio.run(broker.dispatch(engine, [op, key, revision]))

    with (
        patch.object(engine, "isolated", return_value=True),
        patch.object(engine, "context") as ctx,
    ):
        engine.save("work", "fixture-a", True)
        engine.save("personal", "fixture-b", True)
        revision = request("select", "work")
        assert request("validate", "work", revision) == ""
        with pytest.raises(BrowserError):
            request("read", "personal", revision)
        engine.save("work", "fixture-a", False)
        current = request("select", "work")
        for op in ("read", "share", "execute"):
            with pytest.raises(BrowserError):
                request(op, "work", current)
        engine.save("work", "fixture-a", True)
        with pytest.raises(BrowserError):
            request("read", "work", revision)
        assert request("validate", "work", request("select", "work")) == ""
        ctx.assert_not_called()
