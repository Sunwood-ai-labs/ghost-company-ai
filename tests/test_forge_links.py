import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import pytest

from ghostco.config import legacy_ids
from ghostco.forge_links import Link, bind, read, unbind
from ghostco.ledger import Scope

SCOPE = Scope("site", "owner", "channel", "root")
LINK = Link("repo-1", "a" * 64, 1, 2, "b" * 40, 17)


def test_receiver_can_start_with_case_links_but_still_detects_legacy_ledger(tmp_path):
    bind(tmp_path, SCOPE, LINK)
    assert legacy_ids(tmp_path, "http://127.0.0.1:18065", "owner") == set()
    assert read(tmp_path, SCOPE) == LINK
    (tmp_path / "data" / "old.db").touch()
    with pytest.raises(ValueError, match="旧台帳"):
        legacy_ids(tmp_path, "http://127.0.0.1:18065", "owner")


@pytest.mark.parametrize(
    "change",
    [{"alias": bad} for bad in ("", "1x", "-x", "A", "a_b", "a" * 25, None)]
    + [
        {"identity": "A" * 64},
        {"identity": "0" * 63},
        {"identity": False},
        {"issue": None, "pr": None, "head": ""},
        {"issue": 2},
        {"pr": None},
        {"head": ""},
        {"head": "C" * 40},
        {"head": "0" * 39},
        {"head": None},
    ]
    + [{field: bad} for field in ("issue", "pr") for bad in (True, 0, -1, 2**31, 1.5, "1")],
)
def test_invalid_link(change):
    with pytest.raises(ValueError):
        replace(LINK, **change)


@pytest.mark.parametrize("field", ("site", "owner", "channel", "root"))
def test_scope_isolation(tmp_path, field):
    empty = replace(SCOPE, **{field: " "})
    for operation, args in ((read, ()), (bind, (LINK,)), (unbind, (LINK,))):
        with pytest.raises(ValueError):
            operation(tmp_path, empty, *args)
    assert read(tmp_path, SCOPE) is None
    assert not (tmp_path / "data").exists()
    other = replace(SCOPE, **{field: "other"})
    bind(tmp_path, SCOPE, LINK)
    assert read(tmp_path, other) is None
    with pytest.raises(ValueError):
        unbind(tmp_path, other, LINK)
    bind(tmp_path, other, LINK)
    unbind(tmp_path, other, LINK)
    assert read(tmp_path, SCOPE) == LINK


@pytest.mark.parametrize(
    "change",
    [
        {"alias": "other"},
        {"identity": "d" * 64},
        {"repo_id": 32},
        {"issue": None},
        {"pr": 3},
        {"head": "c" * 40},
    ],
)
def test_no_replacement_or_stale_delete(tmp_path, change):
    bind(tmp_path, SCOPE, LINK)
    changed = replace(LINK, **change)
    with pytest.raises(ValueError):
        bind(tmp_path, SCOPE, LINK)
    with pytest.raises(ValueError):
        bind(tmp_path, SCOPE, changed)
    with pytest.raises(ValueError):
        unbind(tmp_path, SCOPE, changed)
    assert read(tmp_path, SCOPE) == LINK


@pytest.mark.parametrize(
    "link",
    [
        Link("a", "1" * 64, 2**31 - 1, None, "", 33),
        Link("z" * 24, "2" * 64, None, 2**31 - 1, "0" * 40, 34),
    ],
)
def test_restart_and_unbind(tmp_path, link):
    bind(tmp_path, SCOPE, link)
    assert (tmp_path / "data/forge/links.sqlite3").is_file()
    code = (
        "from pathlib import Path; from ghostco.forge_links import read, Link; "
        "from ghostco.ledger import Scope; "
        f"assert read(Path({str(tmp_path)!r}), {SCOPE!r}) == {link!r}"
    )
    subprocess.run([sys.executable, "-B", "-c", code], check=True, timeout=5)
    unbind(tmp_path, SCOPE, link)
    assert read(tmp_path, SCOPE) is None
    with pytest.raises(ValueError):
        unbind(tmp_path, SCOPE, link)


def test_concurrent_first_insert(tmp_path):
    barrier = Barrier(4, timeout=5)

    def insert(issue):
        link = replace(LINK, issue=issue)
        barrier.wait()
        try:
            bind(tmp_path, SCOPE, link)
        except ValueError:
            return None
        return link

    with ThreadPoolExecutor(max_workers=4) as pool:
        winners = [link for link in pool.map(insert, range(3, 7)) if link]
    assert len(winners) == 1
    assert read(tmp_path, SCOPE) == winners[0]
