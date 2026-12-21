"""A model's verdict never counts as evidence of reading a Commons source."""

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

ORDER = "出荷/注文書.md"
CHECKS = "出荷/検査.txt"
SALES = ("sales", ORDER)
QUALITY = ("qa", CHECKS)


class Space:
    def __init__(self):
        self.files = {ORDER: "必要28台\r\n", CHECKS: "検査合格19台\n"}
        self.calls = []

    def read_file(self, path):
        self.calls.append(path)
        text = self.files[path]
        if isinstance(text, Exception):
            raise text
        if isinstance(text, dict):
            return dict(text)
        raw = text.encode()
        return {
            "path": path,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "content": text,
            "size": len(raw),
        }


def test_receipt_is_per_assignment_and_review():
    from ghostco.source_review import IncompleteReview, SourceReview

    space = Space()
    required = [SALES, QUALITY, ("qa", ORDER)]
    first = SourceReview(space, required)
    other = SourceReview(space, required)
    required.clear()
    assert not space.calls
    assert first.read(*SALES) == space.files[ORDER]
    assert other.read(*QUALITY) == space.files[CHECKS]
    with pytest.raises(IncompleteReview) as rejected:
        first.require_current()
    assert rejected.value.unread == (2, 3)
    assert rejected.value.changed == rejected.value.unavailable == ()
    assert space.calls == [ORDER, CHECKS, ORDER]
    assert ORDER not in str(rejected.value) and CHECKS not in str(rejected.value)
    with pytest.raises(ValueError):
        first.read("desk", ORDER)
    assert first.read("qa", ORDER) == space.files[ORDER]
    assert first.read(*QUALITY) == space.files[CHECKS]
    space.calls.clear()
    assert first.require_current() == ("必要28台\r\n", "検査合格19台\n", "必要28台\r\n")
    assert space.calls == [ORDER, CHECKS]
    with pytest.raises(IncompleteReview) as still_missing:
        other.require_current()
    assert still_missing.value.unread == (1, 3)


def test_reviewer_of_the_new_copy_does_not_refresh_the_first_reviewer():
    from ghostco.source_review import IncompleteReview, SourceReview

    space = Space()
    dispatch = ("dispatch", ORDER)
    review = SourceReview(space, [SALES, dispatch])
    review.read(*SALES)
    space.files[ORDER] = "必要30台\n"
    review.read(*dispatch)

    with pytest.raises(IncompleteReview) as stale:
        review.require_current()
    assert stale.value.changed == (1,)
    with pytest.raises(IncompleteReview) as invalidated:
        review.require_current()
    assert invalidated.value.unread == (1,)
    review.read(*SALES)
    assert review.require_current() == ("必要30台\n", "必要30台\n")


def test_positive_verdict_does_not_replace_the_missing_shipment_read():
    from ghostco.source_review import IncompleteReview, SourceReview

    space = Space()
    shipment = ("buyer", "出荷/輸送中.txt")
    space.files[shipment[1]] = "輸送中4台"
    review = SourceReview(space, [SALES, QUALITY, shipment])
    review.read(*SALES)
    review.read(*QUALITY)
    delivered = []

    def handoff(verdict):
        if verdict == "OK":
            delivered.append(review.require_current())

    with pytest.raises(IncompleteReview) as missing:
        handoff("OK")
    assert missing.value.unread == (3,)
    assert not delivered
    review.read(*shipment)
    handoff("OK")
    assert delivered == [(space.files[ORDER], space.files[CHECKS], "輸送中4台")]


def test_changed_content_invalidates_old_read_even_if_restored():
    from ghostco.source_review import IncompleteReview, SourceReview

    space = Space()
    review = SourceReview(space, [SALES, QUALITY])
    original = review.read(*SALES)
    review.read(*QUALITY)
    assert review.require_current()
    space.files[ORDER] = "必要28台\n"
    with pytest.raises(IncompleteReview) as new:
        review.require_current()
    assert new.value.changed == (1,) and new.value.unread == ()
    space.files[ORDER] = original
    with pytest.raises(IncompleteReview) as discarded:
        review.require_current()
    assert discarded.value.unread == (1,)
    review.read(*SALES)
    assert review.require_current() == (original, space.files[CHECKS])


def test_diagnostics_are_numbered_and_do_not_reveal_data():
    from ghostco.source_review import IncompleteReview, SourceReview

    space = Space()
    review = SourceReview(space, [SALES, QUALITY, ("ops", ORDER)])
    review.read(*SALES)
    review.read(*QUALITY)
    space.files[ORDER] = "要求変更"
    space.files[CHECKS] = OSError("private-path")
    with pytest.raises(IncompleteReview) as rejected:
        review.require_current()
    e = rejected.value
    assert (e.unread, e.changed, e.unavailable) == ((3,), (1,), (2,))
    assert all(secret not in str(e) for secret in (ORDER, CHECKS, "要求変更", "private-path"))
    assert e.__context__ is None
    with pytest.raises(IncompleteReview) as lost:
        review.require_current()
    assert lost.value.unread == (1, 2, 3)


@pytest.mark.parametrize(
    "damage",
    [
        {"path": ORDER.lower() + " "},
        {"sha256": "a" * 64},
        {"size": True},
        {"size": 99},
        {"content": "では別の資料で"},
        {"content": b"invalid"},
        {"content": "\udcff"},
        {"content": "a\0b", "size": 3, "sha256": hashlib.sha256(b"a\0b").hexdigest()},
        {"content_b64": "eQ=="},
        {"content": "あ" * 180000},
        ValueError("private-path"),
        FileNotFoundError("private-path"),
    ],
    ids=[
        "wrong-path",
        "wrong-digest",
        "bool-size",
        "truncated",
        "mismatched-text",
        "bytes",
        "surrogate",
        "nul",
        "binary",
        "large",
        "bad",
        "missing",
    ],
)
def test_damaged_refresh_never_retains_an_earlier_success(damage):
    from ghostco.source_review import IncompleteReview, SourceReview

    space = Space()
    review = SourceReview(space, [SALES])
    original = review.read(*SALES)
    space.files[ORDER] = (space.read_file(ORDER) | damage) if isinstance(damage, dict) else damage
    with pytest.raises(ValueError) as bad:
        review.read(*SALES)
    assert "private-path" not in str(bad.value) and ORDER not in str(bad.value)
    space.files[ORDER] = original
    with pytest.raises(IncompleteReview) as fresh:
        review.require_current()
    assert fresh.value.unread == (1,)


@pytest.mark.parametrize(
    "entries",
    [
        [],
        [SALES, SALES],
        [SALES, ("sales", ORDER.upper())],
        [("", "doc")],
        [("qa ", "doc")],
        [("qa", "")],
        [("qa", "/order")],
        [("qa", "C:/order.md")],
        [("qa", "a//b")],
        [("qa", "a/../b")],
        [("qa", "private\nname")],
        [("qa", r"path\to\file")],
        [("qa", "../a")],
        [("qa", "a/./b")],
        [("qa", "a/b.")],
        [("qa", "con.txt")],
        [("qa", " a")],
        [("qa", "x" * 241)],
        [("qa", None)],
        [("qa", 1)],
        ["a1"],
        [("qa", f"{i}.txt") for i in range(65)],
    ],
)
def test_no_empty_or_ambiguous_requirements(entries):
    from ghostco.source_review import SourceReview

    space = Space()
    with pytest.raises(ValueError):
        SourceReview(space, entries)
    assert not space.calls


def test_only_operator_script_gets_the_module(tmp_path):
    from ghostco.native import command

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "harness.py").touch()
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import json, sys\n"
        "print(json.dumps([sys.argv, sys.path, 'ghostco_review' in sys.modules]))\n",
        encoding="utf8",
    )

    def run(operator):
        env = {"PATH": ""}
        if os.name == "nt":
            env["SystemRoot"] = os.environ["SystemRoot"]
        cmd = command(tmp_path, "集計 A", "--test", script=probe, operator_sdk=operator)
        return json.loads(subprocess.check_output(cmd, cwd=tmp_path, env=env, timeout=8))

    regular = run(False)
    opted_in = run(True)
    assert regular[:2] == opted_in[:2]
    assert Path(opted_in[0][0]) == probe.resolve()
    assert opted_in[0][1:] == ["集計 A", "--test"]
    assert regular[2] is False and opted_in[2] is True
    assert not any("site-packages" in path for path in opted_in[1])
    with pytest.raises(ValueError):
        command(tmp_path, "chat", operator_sdk=True)
