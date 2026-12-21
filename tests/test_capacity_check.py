"""Review exactly the measured report, without another filesystem usage query."""

import hashlib
import io
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from ghostco import native, native_capacity


def invoke(monkeypatch, data, *args):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
    return native.main(["capacity-check", *args])


def test_check_uses_integer_bytes_before_rounding(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    # Both display 20.00%, but only the first volume is below the threshold.
    volume = native_capacity._volume
    monkeypatch.setattr(
        native_capacity,
        "_volume",
        lambda raw: (raw, raw) if raw in ("first", "second") else volume(raw),
    )
    monkeypatch.setattr(
        native_capacity.shutil,
        "disk_usage",
        lambda path: SimpleNamespace(total=1_000_000, free=199_999 if path == "first" else 200_000),
    )
    report = tmp_path / "点検-1.md"
    assert (
        native.main(
            [
                "capacity",
                "first",
                "second",
                "first",
                "--min-free-percent",
                "20",
                "--report",
                report.name,
                "--json",
            ]
        )
        == 0
    )
    buf = capsys.readouterr().out.encode()
    packet = json.loads(buf)
    raw = report.read_bytes()
    assert raw.count(b"20.00%") == 2
    assert packet["report_sha256"] == hashlib.sha256(raw).hexdigest()
    assert datetime.strptime(packet["report_utc"], "%Y-%m-%d %H:%M:%S UTC")
    monkeypatch.setattr(
        native_capacity.shutil, "disk_usage", lambda _: pytest.fail("new measurement")
    )
    monkeypatch.setattr(native, "checked", lambda *_: pytest.fail("native runtime loaded"))
    assert invoke(monkeypatch, buf, report.name, "--warnings", "1", "--json") == 0
    ok = json.loads(capsys.readouterr().out)
    assert ok["match"] is True and ok["computed"] == ok["claimed"] == 1
    assert ok["report_sha256"] == packet["report_sha256"]
    assert invoke(monkeypatch, buf, report.name, "--warnings", "0", "--json") == 1
    wrong = json.loads(capsys.readouterr().out)
    assert wrong["match"] is False and wrong["computed"] == 1 and wrong["claimed"] == 0
    assert invoke(monkeypatch, buf, report.name, "--warnings", "0") == 1
    msg = capsys.readouterr().out
    assert "不一致" in msg and "0件" in msg and "1件" in msg and report.name not in msg
    assert report.read_bytes() == raw and list(tmp_path.iterdir()) == [report]


def test_real_cli_compares_only_the_supplied_report(tmp_path):
    report = tmp_path / "private-report.md"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GHOSTCO_", "NEKOSHIFT_"))}
    env.update(
        PYTHONUTF8="1",
        GHOSTCO_HOME=str(tmp_path / "must-not-exist"),
        PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"),
    )

    def run(*args, packet=b""):
        return subprocess.run(
            [sys.executable, "-B", "-m", "ghostco", "native", *args],
            cwd=tmp_path,
            check=False,
            input=packet,
            capture_output=True,
            timeout=12,
            env=env,
        )

    measure = run("capacity", ".", "--json", "--report", report.name)
    assert measure.returncode == 0
    packet = measure.stdout
    expected = json.loads(packet)["warning_count"]
    assert (
        run("capacity-check", report.name, "--warnings", str(expected), packet=packet).returncode
        == 0
    )
    reason = run("capacity-check", report.name, "--warnings", str(1 - expected), packet=packet)
    assert reason.returncode == 1
    assert "不一致" in reason.stdout.decode()
    report.write_bytes(report.read_bytes().replace(b"\n", b"\r\n"))
    refusal = run("capacity-check", report.name, "--warnings", str(expected), packet=packet)
    assert refusal.returncode == 2 and not refusal.stdout
    assert b"private-report" not in refusal.stderr
    assert list(tmp_path.iterdir()) == [report]


def test_no_report_json_is_unchanged_and_unusable_as_proof(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert native.main(["capacity", "--json"]) == 0
    plain = capsys.readouterr().out.encode()
    assert set(json.loads(plain)) == {
        "version",
        "min_free_percent",
        "volumes",
        "total_bytes",
        "free_bytes",
        "warning_count",
    }
    assert invoke(monkeypatch, plain, "none.md", "--warnings", "0") == 2
    assert not list(tmp_path.iterdir())


def test_report_identity_and_claim_are_mandatory(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    name = "secret.md"
    assert native.main(["capacity", "--report", name, "--json"]) == 0
    packet = capsys.readouterr().out.encode()
    original = Path(name).read_bytes()
    for args in (
        [name],
        [name, "--warnings", "-1"],
        [name, "--warnings", "1.0"],
        [name, "--warnings", "1", "--warnings", "0"],
        [name, "--warnings", "0", "--unknown"],
        ["../secret.md", "--warnings", "1"],
        [str(tmp_path / name), "--warnings", "1"],
        ["NUL.md", "--warnings", "1"],
        ["missing.md", "--warnings", "0"],
    ):
        assert invoke(monkeypatch, packet, *args) == 2
        result = capsys.readouterr()
        assert not result.out and "secret" not in result.err
    for changed in [original + b"\n", b"x" * 16385, original.replace(b"UTC", b"GMT")]:
        Path(name).write_bytes(changed)
        assert invoke(monkeypatch, packet, name, "--warnings", "0") == 2
        assert not capsys.readouterr().out
        # Even a replacement digest cannot make a noncanonical table legitimate.
        forged = dict(json.loads(packet), report_sha256=hashlib.sha256(changed).hexdigest())
        assert invoke(monkeypatch, json.dumps(forged).encode(), name, "--warnings", "0") == 2
        assert not capsys.readouterr().out


def test_report_link_is_rejected(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert native.main(["capacity", "--report", "actual.md", "--json"]) == 0
    packet = capsys.readouterr().out.encode()
    os.link("actual.md", "alias.md")
    assert invoke(monkeypatch, packet, "alias.md", "--warnings", "0") == 2
    assert not capsys.readouterr().out
    if os.name != "nt":
        Path("alias.md").unlink()
        Path("alias.md").symlink_to("actual.md")
        assert invoke(monkeypatch, packet, "alias.md", "--warnings", "0") == 2
        assert not capsys.readouterr().out
