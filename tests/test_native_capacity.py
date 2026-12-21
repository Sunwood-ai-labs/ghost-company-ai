import json
import os
import stat
from types import SimpleNamespace

import pytest

from ghostco import native_capacity as capacity


def test_unique_volumes(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(capacity, "_volume", lambda path: (path, path[0]))

    def usage(path):
        calls.append(path)
        return SimpleNamespace(total=1000, free=150 if path == "alpha" else 149)

    monkeypatch.setattr(capacity.shutil, "disk_usage", usage)
    assert capacity.main(["alpha", "--json", "beta", "another"]) == 0
    output = capsys.readouterr().out
    data = json.loads(output)
    assert calls == ["alpha", "beta"]
    assert "alpha" not in output and "beta" not in output
    assert data["version"] == 1 and data["warning_count"] == 1
    assert (data["total_bytes"], data["free_bytes"]) == (2000, 299)
    assert [v["inputs"] for v in data["volumes"]] == [[1, 3], [2]]
    assert [v["warning"] for v in data["volumes"]] == [False, True]


@pytest.mark.parametrize(
    "args",
    [["--min-free-percent", value] for value in ("0", "100", "1.5", "private")]
    + [["private"] * 17, ["--private"], [""]],
)
def test_invalid_arguments(args, capsys):
    assert capacity.main(args) == 2
    captured = capsys.readouterr()
    assert not captured.out and "private" not in captured.err


def test_reject_link_in_parent(monkeypatch, tmp_path, capsys):
    original = os.lstat

    def fake(path, **kwargs):
        if os.fspath(path) == str(tmp_path):
            return SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=0)
        return original(path, **kwargs)

    monkeypatch.setattr(os, "lstat", fake)
    monkeypatch.setattr(capacity.shutil, "disk_usage", lambda _: pytest.fail("probed"))
    assert capacity.main([str(tmp_path / "private")]) == 2
    assert "private" not in capsys.readouterr().err


@pytest.mark.skipif(os.name != "nt", reason="Windows drive checks")
def test_windows_rejections(monkeypatch):
    monkeypatch.setattr(capacity, "_local_drive", lambda _: (_ for _ in ()).throw(OSError()))
    monkeypatch.setattr(os, "lstat", lambda _: pytest.fail("probed"))
    for path in (r"\\host\share", r"\\?\C:\private", r"\\.\disk", r"Z:\private"):
        assert capacity.main([path]) == 2


def test_actual_local_read(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    expected = capacity.shutil.disk_usage(tmp_path)
    before = list(tmp_path.iterdir())
    assert capacity.main(["--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert len(data["volumes"]) == 1
    assert data["total_bytes"] == expected.total
    assert 0 <= data["free_bytes"] <= expected.total
    assert data["min_free_percent"] == 15
    assert list(tmp_path.iterdir()) == before


def test_table_and_limit(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(capacity.shutil, "disk_usage", lambda _: SimpleNamespace(total=100, free=1))
    assert capacity.main([str(tmp_path)] * 16 + ["--min-free-percent", "1"]) == 0
    out = capsys.readouterr().out
    assert "正常" in out and "警告 0 件" in out and "15, 16" in out and str(tmp_path) not in out
    assert capacity.main([str(tmp_path), "--min-free-percent", "99"]) == 0
    assert "警告 1 件" in capsys.readouterr().out
    assert capacity.main([str(tmp_path / "missing")]) == 2
    assert "missing" not in capsys.readouterr().err


def test_reparse_point(tmp_path, monkeypatch):
    original = os.lstat

    def fake(path, **kwargs):
        if os.fspath(path) == str(tmp_path):
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=1024)
        return original(path, **kwargs)

    monkeypatch.setattr(os, "lstat", fake)
    monkeypatch.setattr(capacity.shutil, "disk_usage", lambda _: pytest.fail("probed"))
    assert capacity.main([str(tmp_path)]) == 2


@pytest.mark.skipif(os.name != "nt", reason="Windows reparse attributes")
def test_attributes_checked_before_lstat(tmp_path, monkeypatch):
    import ctypes

    original = os.lstat

    def guard(path, **kwargs):
        if os.fspath(path) == str(tmp_path):
            pytest.fail("lstat could resolve a reparse point")
        return original(path, **kwargs)

    monkeypatch.setattr(os, "lstat", guard)
    monkeypatch.setattr(
        ctypes.windll.kernel32,
        "GetFileAttributesW",
        lambda path: 1024 if path == str(tmp_path) else 16,
    )
    assert capacity.main([str(tmp_path)]) == 2
