import io
import json
import subprocess
import sys

import pytest

from ghostco import native_lessons

ARGS = ["--since", "2026-01-01", "--until", "2026-01-31"]


def row(**changes):
    fields = {
        "date": "2026-01-01",
        "role": "dev",
        "attempt": "a000001",
        "issue": "quantity",
        "corrected": False,
    }
    return json.dumps(fields | changes).encode() + b"\n"


def invoke(monkeypatch, capsys, data, args=ARGS):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
    code = native_lessons.main(args)
    streams = capsys.readouterr()
    assert "a000001" not in streams.out + streams.err
    assert "PRIVATE" not in streams.out + streams.err
    return code, streams.out, streams.err


def test_distinct_attempts_and_corrections(monkeypatch, capsys):
    data = (
        row(date="2025-12-31", corrected=True)
        + row() * 2
        + row(attempt="a000002", date="2026-01-31")
        + row(role="qa") * 2
        + row(issue="missing_check")
        + row(issue="missing_check", corrected=True) * 2
    )
    code, out, err = invoke(monkeypatch, capsys, data)
    assert code == 0 and not err
    report = json.loads(out)
    assert report["review_only"] is True
    assert report["input_rows"] == 9 and report["in_range_rows"] == 8
    repeated, corrected = report["candidates"]
    assert repeated["attempt_count"] == 2 and repeated["source_rows"] == [2, 4]
    assert corrected["correction_count"] == 1 and corrected["source_rows"] == [8]
    for item in report["candidates"]:
        assert item["role"] == "dev" and item["hypothesis"]["status"] == "unverified"
        assert item["observed"] and item["next_action"] and item["acceptance"]
    limited = json.loads(invoke(monkeypatch, capsys, data, ARGS + ["--limit", "1"])[1])
    assert limited["candidates"] == [repeated] and limited["eligible_groups"] == 2


@pytest.mark.parametrize(
    "bad",
    [
        row(text="PRIVATE"),
        row(date="2026-02-30"),
        row(date="20260101"),
        row(corrected=1),
        row(attempt="PRIVATE"),
        row(role=[]),
        row(issue="PRIVATE"),
        b"{}\n",
        b"\xff",
        b"\n",
        b"[]",
        b"[" * 1500,
        b'{"role":"dev",' + row()[1:],
        row() * 1000,
        b" " * 131072 + row(),
    ],
)
def test_invalid_batch_is_atomic(monkeypatch, capsys, bad):
    code, out, err = invoke(monkeypatch, capsys, row(corrected=True) + bad)
    assert code == 2 and not out and err


@pytest.mark.parametrize(
    "args",
    [
        [],
        ARGS[:2],
        ARGS[::-1],
        ARGS[:3] + ["2026-02-01"],
        ARGS[:3] + ["2025-12-31"],
        ARGS + ["--limit", "0"],
        ARGS + ["--limit", "21"],
        ARGS + ARGS,
        ARGS + ["PRIVATE"],
    ],
)
def test_bad_options(monkeypatch, capsys, args):
    code, out, err = invoke(monkeypatch, capsys, row(), args)
    assert code == 2 and not out and err


def test_real_stdin():
    for data, expected in [(row(corrected=True), 0), (b"\xffPRIVATE", 2)]:
        result = subprocess.run(
            [sys.executable, "-m", "ghostco.native_lessons", *ARGS],
            check=False,
            input=data,
            capture_output=True,
            timeout=3,
        )
        assert result.returncode == expected
        assert b"PRIVATE" not in result.stderr
        if expected == 0:
            assert json.loads(result.stdout)["candidates"][0]["source_rows"] == [1]
        else:
            assert not result.stdout


def test_exact_bounds_and_no_duplicate_candidate(monkeypatch, capsys):
    data = row() * 1000
    data = b" " * (131072 - len(data)) + data
    code, out, err = invoke(monkeypatch, capsys, data)
    assert code == 0 and not err
    assert json.loads(out)["candidates"] == []
    assert invoke(monkeypatch, capsys, b" " + data)[0] == 2
