import io
import json
import sys
from types import SimpleNamespace

import pytest

from ghostco import native, native_capacity


@pytest.fixture
def evidence(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        native_capacity.shutil, "disk_usage", lambda _: SimpleNamespace(total=1000, free=400)
    )
    args = ["capacity", ".", "--min-free-percent", "20", "--json", "--report", "check.md"]
    assert native.main(args) == 0
    return json.loads(capsys.readouterr().out)


def check(monkeypatch, capsys, payload, expected=2, warnings=0):
    if not isinstance(payload, bytes):
        payload = json.dumps(payload).encode()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8"))
    args = ["capacity-check", "check.md", "--warnings", str(warnings), "--json"]
    assert native.main(args) == expected
    out, err = capsys.readouterr()
    if expected:
        for marker in ("check.md", "private-marker", "容量点検", "入力番号"):
            assert marker not in out + err
    if expected == 2:
        assert not out and "report_sha256" not in err


@pytest.mark.parametrize("command", ["capacity", "capacity-check", "lessons"])
def test_reports_reject_profiles_without_echoing_paths(command, capsys):
    with pytest.raises(SystemExit) as exc:
        native.main(["--profile", "qa", command, "private-marker.md", "--json"])
    assert exc.value.code == 2
    assert "private-marker" not in capsys.readouterr().err


def test_evidence_control_and_count_mismatch(evidence, monkeypatch, capsys):
    check(monkeypatch, capsys, evidence, expected=0)
    check(monkeypatch, capsys, evidence, expected=1, warnings=1)


@pytest.mark.parametrize(
    "key,value",
    [
        ("version", True),
        ("version", 1.0),
        ("min_free_percent", "20"),
        ("min_free_percent", 0),
        ("min_free_percent", 100),
        ("warning_count", False),
        ("warning_count", 1),
        ("total_bytes", 1000.0),
        ("free_bytes", -1),
        ("volumes", {}),
        ("volumes", []),
        ("volumes", [None]),
        ("report_sha256", "A" * 64),
        ("report_sha256", "a" * 63),
        ("report_sha256", "g" * 64),
        ("report_utc", "2025-02-29 12:00:00 UTC"),
        ("report_utc", "2026-01-01T12:00:00Z"),
        ("private-marker", "private-marker"),
    ],
)
def test_invalid_fields(evidence, monkeypatch, capsys, key, value):
    evidence[key] = value
    check(monkeypatch, capsys, evidence)


@pytest.mark.parametrize(
    "key,value",
    [
        ("inputs", []),
        ("inputs", [True]),
        ("inputs", [1.0]),
        ("inputs", [1, 1]),
        ("inputs", [2, 1]),
        ("inputs", [1, 3]),
        ("inputs", list(range(1, 18))),
        ("inputs", "1"),
        ("warning", 0),
        ("warning", True),
        ("total_bytes", 0),
        ("free_bytes", 1001),
        ("private-marker", "private-marker"),
    ],
)
def test_invalid_volume(evidence, monkeypatch, capsys, key, value):
    evidence["volumes"][0][key] = value
    check(monkeypatch, capsys, evidence)


@pytest.mark.parametrize("first,second", [([1], [1]), ([2], [1]), ([1], [3])])
def test_invalid_volume_order_or_partition(evidence, monkeypatch, capsys, first, second):
    row = evidence["volumes"][0]
    evidence["volumes"] = [dict(row, inputs=first), dict(row, inputs=second)]
    for key in ("total_bytes", "free_bytes"):
        evidence[key] *= 2
    check(monkeypatch, capsys, evidence)


@pytest.mark.parametrize("key", ["total_bytes", "free_bytes"])
def test_changed_sum(evidence, monkeypatch, capsys, key):
    evidence[key] += 1
    check(monkeypatch, capsys, evidence)


@pytest.mark.parametrize("key", ["report_sha256", "report_utc", "version", "inputs", "warning"])
def test_missing_field(evidence, monkeypatch, capsys, key):
    target = evidence["volumes"][0] if key in ("inputs", "warning") else evidence
    del target[key]
    check(monkeypatch, capsys, evidence)


def test_invalid_wire_format(evidence, monkeypatch, capsys):
    raw = json.dumps(evidence).encode()
    for key in (b'"version": 1', b'"inputs": [1]'):
        assert raw.count(key) == 1
        check(monkeypatch, capsys, raw.replace(key, key + b", " + key))
    check(monkeypatch, capsys, raw.ljust(16_385))
    check(monkeypatch, capsys, b'{"private-marker":"\xff"}')
    check(monkeypatch, capsys, raw + b"{}")
    check(monkeypatch, capsys, b"[]")
