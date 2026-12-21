"""The native entry point is explicit, read-only on inspection, and fails closed."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest


def cli(home, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GHOSTCO_", "NEKOSHIFT_"))}
    env.update(GHOSTCO_HOME=str(home), PYTHONUTF8="1")
    return subprocess.run(
        [sys.executable, "-B", "-m", "ghostco", "native", *args],
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=15,
        check=False,
    )


def test_inspect_before_install_creates_no_data(tmp_path):
    home = tmp_path / "empty"
    p = cli(home, "check")
    assert p.returncode == 1 and "ghostco native install" in p.stderr
    assert not home.exists()
    p = cli(home, "run", "ghost", "status")
    assert p.returncode == 1 and "ghostco native install" in p.stderr
    assert not home.exists()


def test_terminal_adapter_is_specific_to_operator_chat(tmp_path):
    from ghostco.native import command

    args = command(tmp_path, "chat", "--help")
    assert Path(args[-3]).name == "native_terminal.py"
    assert args[-2:] == ["chat", "--help"]
    assert not any(
        value.endswith("native_terminal.py") for value in command(tmp_path, "ghost", "list")
    )
    explicit = command(tmp_path, "chat", script=Path(__file__))
    assert explicit[-2:] == [str(Path(__file__).resolve()), "chat"]


def test_command_targets_the_actual_interpreter(tmp_path):
    """Stopping a conversation must not leave a Windows venv child waiting on a pipe."""
    from ghostco.native import command

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "harness.py").touch()
    sample = tmp_path / "identity.py"
    sample.write_text("import os; print(os.getpid())", encoding="utf8")
    process = subprocess.Popen(command(tmp_path, script=sample), stdout=subprocess.PIPE, text=True)
    stdout, _ = process.communicate(timeout=10)
    assert process.returncode == 0
    assert int(stdout) == process.pid


def test_corrupt_archive_is_rejected_before_extraction(tmp_path):
    package = tmp_path / "reference.tar.gz"
    package.write_bytes(b"not upstream")
    home = tmp_path / "room"
    p = cli(home, "install", "--archive", str(package), "--wheels", str(tmp_path))
    assert p.returncode == 1 and "SHA-256" in p.stderr
    assert not (home / "native" / "runtime").exists()
    assert not (home / "native" / "operator").exists()


def test_child_environment_does_not_borrow_host_identity(tmp_path, monkeypatch):
    from ghostco.native import environment

    for name in (
        "GHOSTCO_MM_TOKEN",
        "HARNESS_HOME",
        "HARNESS_DATA",
        "PYTHONPATH",
        "HTTP_PROXY",
        "HOME",
        "GIT_CONFIG_GLOBAL",
        "GH_TOKEN",
        "OPENAI_API_KEY",
        "HARNESS_PACKAGE_ROOTS",
        "ANTHROPIC_AUTH_TOKEN",
    ):
        monkeypatch.setenv(name, "test-canary")
    env = environment(tmp_path)
    assert all("test-canary" not in value for value in env.values())
    for key in ("HARNESS_HOME", "HARNESS_DATA", "HOME", "USERPROFILE", "TEMP"):
        assert Path(env[key]).is_relative_to(tmp_path)
    assert env["HARNESS_DATA"] != env["HARNESS_HOME"]


def test_release_verification_detects_add_edit_remove_and_link(tmp_path):
    from ghostco.native import digest

    p = tmp_path / "test.py"
    p.write_bytes(b"original")
    before = digest(tmp_path)
    assert len(before) == hashlib.sha256().digest_size * 2
    q = tmp_path / "other"
    q.write_bytes(b"other")
    assert digest(tmp_path) != before
    q.unlink()
    p.write_bytes(b"changed")
    assert digest(tmp_path) != before
    p.unlink()
    assert digest(tmp_path) != before
    if os.name != "nt":
        p.symlink_to(tmp_path.parent)
        with pytest.raises(ValueError):
            digest(tmp_path)
