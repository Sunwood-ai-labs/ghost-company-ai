"""Prevent drift between pinned coverage, the implementation notes and their links."""

import csv
import shutil
from pathlib import Path

import pytest

from tools import native_audit as audit


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "docs/comparison"
    folder.mkdir(parents=True)
    for name in ("ghost.csv", "ghost-v070.csv", "ghost-v080.csv"):
        shutil.copyfile(audit.ROOT / "docs/comparison" / name, folder / name)
    for row in rows(tmp_path):
        for name in row["tests"].split():
            file = tmp_path / name
            file.parent.mkdir(exist_ok=True)
            file.write_text("def exercise(): pass\n", encoding="utf-8")
    return tmp_path


def rows(root):
    with (root / "docs/comparison/ghost-v080.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def change(root, data):
    with (root / "docs/comparison/ghost-v080.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)


def test_regenerate_and_read_back(root):
    assert audit.check(root, write=True) == []
    assert audit.check(root) == []
    report = root / "docs/comparison/ghost-v080.md"
    text = report.read_text(encoding="utf-8")
    assert text.count("| GB-") == 82
    assert "GB-82" in text and audit.REVISION in text
    assert "条件代替" in text and "本人DM" in text
    assert "(../../tools/lab_native_" in text and "/issues/88)" in text
    report.write_text(text.replace("GB-82", "GB-00"), encoding="utf-8")
    assert audit.check(root)
    assert audit.check(root, write=True) == [] and not audit.check(root)


@pytest.mark.parametrize(
    "field,value",
    [
        ("evidence", "全機能対応"),
        ("entry", "全部"),
        ("source", "docs/other.py:1"),
        ("issue", "100"),
        ("id", "GB-02"),
        ("feature", "new"),
        ("limit", " "),
        ("observed", "x\ny"),
        ("tests", "../tools/lab_native_say.py"),
        ("tests", "tools/lab_native_missing.py"),
        ("tests", "tools/lab_native_say.py tools/lab_native_say.py"),
    ],
)
def test_invalid_evidence_cannot_be_published(root, field, value):
    data = rows(root)
    data[0][field] = value
    change(root, data)
    with pytest.raises(ValueError):
        audit.check(root, write=True)
    assert not (root / "docs/comparison/ghost-v080.md").exists()


def test_missing_item_fails(root):
    change(root, rows(root)[:-1])
    with pytest.raises(ValueError):
        audit.check(root, write=True)


def test_upstream_reference_points_to_a_real_line(root):
    item = rows(root)[0]
    source = root / "upstream" / Path(item["source"].split(":")[0])
    source.parent.mkdir(parents=True)
    source.write_text("too short\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing line"):
        audit.check(root, upstream=root / "upstream", write=True)
