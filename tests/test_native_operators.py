import json
import os
import subprocess
import sys
from pathlib import Path


def invoke(tmp, *args, stdin=b""):
    home = tmp / "absent"
    result = subprocess.run(
        [sys.executable, "-B", "-m", "ghostco", "native", *args],
        check=False,
        input=stdin,
        timeout=15,
        capture_output=True,
        cwd=tmp,
        env={
            **os.environ,
            "GHOSTCO_HOME": str(home),
            "PYTHONUTF8": "1",
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        },
    )
    assert not home.exists()
    return result


def test_capacity_without_runtime_deduplicates_and_does_not_disclose(tmp_path):
    report = invoke(tmp_path, "capacity", ".", "--json", str(tmp_path), "--min-free-percent", "16")
    assert report.returncode == 0
    data = json.loads(report.stdout)
    assert [v["inputs"] for v in data["volumes"]] == [[1, 2]]
    assert data["total_bytes"] > 0 and data["min_free_percent"] == 16
    assert str(tmp_path) not in report.stdout.decode()
    assert not report.stderr
    bad = invoke(tmp_path, "capacity", "--sensitive-test-filepath")
    assert bad.returncode == 2
    assert b"sensitive-test-filepath" not in bad.stderr


def test_redacted_lessons_are_review_only_without_install(tmp_path):
    options = ("lessons", "--since", "2026-01-02", "--until", "2026-01-05")
    row = (
        b'{"date":"2026-01-03","role":"qa","attempt":"a600001","issue":"quantity","corrected":true}'
    )
    result = invoke(tmp_path, *options, stdin=row + b"\n" + row)
    assert result.returncode == 0 and not result.stderr
    data = json.loads(result.stdout)
    assert data["review_only"] is True and data["eligible_groups"] == 1
    assert data["candidates"][0]["attempt_count"] == 1 and b"a600001" not in result.stdout
    bad = invoke(tmp_path, *options, stdin=row + b"\nordinary private chat")
    assert bad.returncode == 2 and not bad.stdout and b"private chat" not in bad.stderr
