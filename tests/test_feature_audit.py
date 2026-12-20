"""Exercise the comparison CLI in a disposable copy of the four CSV tables."""

import csv
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = {
    "ghost": "Ghost Bot の機能",
    "m3": "M3 Code の機能",
    "ghost-commands": "Ghost Bot のコマンド",
    "m3-tools": "M3 Code のツール定義",
}
TOTALS = {
    "ghost": "82 | 3 | 26 | 50 | 2 | 1",
    "m3": "94 | 6 | 18 | 59 | 9 | 2",
    "ghost-commands": "132 | 7 | 29 | 96 | 0 | 0",
    "m3-tools": "94 | 0 | 13 | 81 | 0 | 0",
}


@pytest.fixture
def audit(tmp_path):
    folder = tmp_path / "docs" / "comparison"
    folder.mkdir(parents=True)
    for slug in SUMMARY:
        shutil.copyfile(ROOT / "docs" / "comparison" / f"{slug}.csv", folder / f"{slug}.csv")
    index = "".join(
        f"| [{title}](comparison/{slug}.md) | {TOTALS[slug]} |\n" for slug, title in SUMMARY.items()
    )
    (folder.parent / "comparison.md").write_text(index, encoding="utf-8")
    (tmp_path / "tools").mkdir()
    script = shutil.copyfile(
        ROOT / "tools" / "feature_audit.py", tmp_path / "tools" / "feature_audit.py"
    )
    spec = importlib.util.spec_from_file_location("feature_audit", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.ROOT == tmp_path
    return module, folder


def change(folder, slug, edit):
    path = folder / f"{slug}.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    edit(rows)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def cli(audit, monkeypatch, capsys):
    module, folder = audit

    def run(mode, expected=""):
        monkeypatch.setattr(sys, "argv", ["feature_audit.py", mode])
        assert module.main() == int(bool(expected))
        captured = capsys.readouterr()
        assert captured.out == expected
        assert captured.err == ""

    run("--write")
    return run, folder


def test_round_trip_and_distinct_actions(cli):
    run, folder = cli
    run("--check")
    summary = (folder / "counts.md").read_text(encoding="utf-8").splitlines()
    for slug, title in SUMMARY.items():
        assert summary.count(f"| [{title}]({slug}.md) | {TOTALS[slug]} |") == 1
    assert summary.count("| 上記のうち agent 別名を除く | 93 | 4 | 22 | 67 | 0 | 0 |") == 1
    for slug, prefix in [("ghost", "GB"), ("m3", "M3")]:
        lines = (folder / f"{slug}.md").read_text(encoding="utf-8").splitlines()
        ids = [line.split("|")[1].strip() for line in lines if line.startswith(f"| {prefix}-")]
        assert ids == [f"{prefix}-{i:02d}" for i in range(1, int(TOTALS[slug].split()[0]) + 1)]


@pytest.mark.parametrize("slug", SUMMARY)
def test_missing_record(audit, slug):
    module, folder = audit
    change(folder, slug, lambda rows: rows.pop())
    with pytest.raises(ValueError, match=f"Expected .* entries in {slug}$"):
        module.load(folder, {})


@pytest.mark.parametrize(
    ("slug", "field", "value", "error"),
    [
        ("ghost", "id", "GB-02", "Invalid feature ID"),
        ("m3", "id", "M3-99", "Invalid feature ID"),
        ("ghost", "feature", None, "Duplicate feature"),
        ("m3-tools", "name", None, "Duplicate feature"),
        ("ghost-commands", "related", "M3-01", "Unresolved feature"),
        ("m3-tools", "related", "M3-95", "Unresolved feature"),
        ("ghost", "source", "../outside.py:1", "Invalid ghost reference"),
        ("m3-tools", "source", "tool.ts:0", "Invalid m3 reference"),
        ("m3", "local", "/src/a.py:1", "Invalid local reference"),
        ("ghost", "test", "test.py", "Invalid local reference"),
        ("m3", "status", "不明", "Duplicate feature or invalid status"),
        ("ghost-commands", "status", "完了", "Duplicate feature or invalid status"),
        ("ghost", "scope", "未完", "Invalid feature ID or incomplete text"),
        ("m3-tools", "notes", "未完", "Unresolved feature or incomplete note"),
    ],
)
def test_invalid_record(audit, slug, field, value, error):
    module, folder = audit

    def edit(rows):
        rows[0][field] = rows[1][field] if value is None else value

    change(folder, slug, edit)
    with pytest.raises(ValueError, match=error):
        module.load(folder, {})


@pytest.mark.parametrize("field", ["count", "name", "source", "related", "status"])
def test_alias_integrity(audit, field):
    module, folder = audit

    def edit(rows):
        alias = next(row for row in rows if row["name"].startswith("agent "))
        if field == "count":
            alias["name"] = "other command"
        elif field == "name":
            alias["name"] = "agent nonexistent"
        else:
            alias[field] = next(row[field] for row in rows if row[field] != alias[field])

    change(folder, "ghost-commands", edit)
    error = "Incorrect alias count" if field == "count" else "Alias points to a different action"
    with pytest.raises(ValueError, match=error):
        module.load(folder, {})


def test_reference_line_boundary(audit):
    module, folder = audit
    (folder / "sample.py").write_text("one\ntwo", encoding="utf-8")
    dirs = {"local": folder}
    module.validate_ref("sample.py:2", "local", dirs, {})
    with pytest.raises(ValueError, match="Missing line in local"):
        module.validate_ref("sample.py:3", "local", dirs, {})


def test_csv_drift_and_repair(cli):
    run, folder = cli
    change(folder, "m3-tools", lambda rows: rows[0].update(notes="変更した操作。"))
    run("--check", "Stale comparison m3-tools.md\n")
    run("--write")
    run("--check")
    assert "変更した操作。" in (folder / "m3-tools.md").read_text(encoding="utf-8")


def test_modified_missing_and_duplicate_summary(cli):
    run, folder = cli
    (folder / "ghost.md").write_text("stale", encoding="utf-8")
    (folder / "counts.md").unlink()
    path = folder.parent / "comparison.md"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    lines[0] *= 2
    lines[1] = lines[1].replace("94 |", "95 |")
    path.write_text("".join(lines), encoding="utf-8")
    run(
        "--check",
        "Stale comparison ghost.md\nStale comparison counts.md\n"
        "Summary mismatch for ghost\nSummary mismatch for m3\n",
    )
