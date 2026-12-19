import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from ghostco import upstream


@pytest.fixture
def dedicated(tmp_path, monkeypatch):
    root = tmp_path / "test venv"
    python = root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    for file in (
        python,
        root / "agent/package.toml",
        root / "agent/settings.toml",
        root / "agent/harness_agent/cli.py",
    ):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    (root / "pyvenv.cfg").write_text("include-system-site-packages = false\n")
    monkeypatch.setenv("GHOSTCO_HARNESS_VENV", str(root))
    return root


@pytest.fixture
def run(monkeypatch):
    runner = Mock(return_value=subprocess.CompletedProcess([], 0))
    monkeypatch.setattr(upstream.subprocess, "run", runner)
    return runner


@pytest.mark.parametrize(
    "argv",
    [
        ["hello"],
        ["say", "hi"],
        ["delete", "default"],
        ["chats", "list"],
        ["queue"],
        ["share", "id", "--card"],
        ["backup", "id"],
        ["serve"],
        ["run"],
        ["upgrade"],
        ["usage", "--budget", "100"],
        ["new", "id", "--card", "private.json"],
        ["new", "id", "--proactive", "active"],
        ["about", "--iden", "id"],
        ["new", "../bad"],
        ["use", "NUL"],
        ["memory", "--identity", "x/y"],
        ["list", "--", "say"],
        ["card", "--to", "x"],
        ["new", "id", "--name", "x\ny"],
    ],
)
def test_reject_before_spawn(argv, dedicated, run):
    assert upstream.main(argv) == 2
    run.assert_not_called()
    assert not (dedicated / "ghostco-home").exists()


def test_help_and_configuration(monkeypatch, run):
    monkeypatch.delenv("GHOSTCO_HARNESS_VENV", raising=False)
    assert upstream.main([]) == 0
    assert upstream.main(["--help"]) == 0
    assert upstream.main(["list"]) == 2
    for path in ("relative", sys.prefix, str(Path.home())):
        monkeypatch.setenv("GHOSTCO_HARNESS_VENV", path)
        assert upstream.main(["list"]) == 2
    run.assert_not_called()


def test_inherited_packages_rejected(dedicated, run):
    (dedicated / "pyvenv.cfg").write_text("include-system-site-packages = true\n")
    assert upstream.main(["list"]) == 2
    run.assert_not_called()


def test_separate_state_and_environment(monkeypatch, dedicated, run):
    for key in (
        "GHOSTCO_HOME",
        "MM_BOT_TOKEN",
        "OPENAI_API_KEY",
        "AWS_PROFILE",
        "SSH_AUTH_SOCK",
        "HTTP_PROXY",
        "PYTHONPATH",
        "HARNESS_HOME",
        "HARNESS_DATA",
    ):
        monkeypatch.setenv(key, "sentinel")
    run.return_value.returncode = 3
    assert upstream.main(["new", "demo", "--name", "テスト & demo"]) == 3
    (cmd,), opts = run.call_args
    assert cmd[1:4] == ["-I", "-X", "utf8"]
    assert cmd[5:] == ["new", "demo", "--name", "テスト & demo"]
    assert Path(cmd[0]).is_relative_to(dedicated)
    assert opts["shell"] is False and opts["timeout"] == 30
    assert opts["stdin"] == subprocess.DEVNULL
    home = dedicated / "ghostco-home"
    assert opts["cwd"] == home
    env = opts["env"]
    assert env["HOME"] == env["USERPROFILE"] == str(home)
    assert env["HARNESS_HOME"] == str(home / "install")
    assert env["HARNESS_DATA"] == str(home / "data")
    assert env["HARNESS_PACKAGE_ROOTS"] == str(dedicated / "agent")
    assert "sentinel" not in env.values()
    assert "PATH" not in env


@pytest.mark.parametrize("event", ["socket.connect", "subprocess.Popen", "os.system"])
def test_offline(event):
    with pytest.raises(PermissionError):
        upstream._offline(event, ())


@pytest.mark.parametrize("core, agent", [("0.94.0", "0.7.0"), ("0.93.0", "0.7.1")])
def test_version_mismatch(monkeypatch, dedicated, core, agent):
    monkeypatch.setattr(sys, "prefix", str(dedicated))
    monkeypatch.setattr(upstream, "version", lambda name: core)
    (dedicated / "agent/package.toml").write_text(f'[package]\nname="agent"\nversion="{agent}"')
    with pytest.raises(ValueError, match="0.93.0"):
        upstream._check_version(dedicated / "agent")


@pytest.mark.parametrize(
    "words",
    [
        ["list", "--json"],
        ["new", "demo", "--style", "friendly"],
        ["use", "demo"],
        ["about", "--identity", "demo"],
        ["card", "--json", "--identity", "demo"],
        ["memory", "--identity", "demo"],
        ["usage", "--range", "week"],
        ["doctor"],
    ],
)
def test_allowed_commands(words, dedicated, run):
    assert upstream.main(words) == 0
    assert run.call_args.args[0][5:] == words


def test_timeout_is_an_error(dedicated, run):
    run.side_effect = subprocess.TimeoutExpired("ghost", 30)
    assert upstream.main(["list"]) == 2
    run.assert_called_once()
