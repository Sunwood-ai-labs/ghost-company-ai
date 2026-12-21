import argparse
import os
from unittest.mock import AsyncMock, patch

import pytest

from ghostco import forge_cli, forge_client, forge_config


@pytest.fixture
def run(tmp_path):
    parser = argparse.ArgumentParser()
    forge_cli.configure(parser.add_subparsers(dest="command", required=True))

    def invoke(*args):
        forge_cli.manage(parser.parse_args(["repo", *args]), tmp_path)

    return invoke


@pytest.fixture
def check():
    with patch.object(forge_client, "check", new_callable=AsyncMock, create=True) as mock:
        yield mock


def test_local_commands(run, check, tmp_path, capsys):
    run("add", "main", "github", "Owner/App")
    run("add", "work", "gitea", "team/app", "--base-url", "https://git.example.org")
    capsys.readouterr()
    run("list")
    output = capsys.readouterr().out
    assert "https://github.com/Owner/App" in output
    assert "https://git.example.org/team/app" in output
    run("remove", "main")
    assert list(forge_config.load(tmp_path)) == ["work"]
    check.assert_not_called()


@pytest.mark.parametrize(
    "args",
    [
        ("add", "x", "github", "a/b", "--base-url", "https://git.example.org"),
        ("add", "x", "gitea", "a/b"),
        ("add", "x", "github", "a/b", "--token-env", "secret"),
        ("check", "secret"),
        ("remove", "secret"),
    ],
)
def test_invalid(run, args, check, tmp_path):
    with pytest.raises(ValueError) as error:
        run(*args)
    assert "secret" not in str(error.value)
    assert forge_config.load(tmp_path) == {}
    check.assert_not_called()


def test_identity(run, check, monkeypatch, tmp_path, capsys):
    key = "GHOSTCO_FORGE_MAIN"
    monkeypatch.setenv(key, "secret")
    run("add", "main", "github", "a/b", "--token-env", key)
    run("list")
    run("check", "main")
    check.assert_awaited_once_with(forge_config.load(tmp_path)["main"], "secret")
    assert os.environ[key] == "secret"
    assert "secret" not in (tmp_path / "repositories.json").read_text()
    output = capsys.readouterr().out
    assert "identity" in output.lower()
    assert "secret" not in output


@pytest.mark.parametrize("reason", ["access", "credential", "connection", "data", "secret"])
def test_check_error(run, check, reason, capsys):
    run("add", "main", "github", "a/b")
    capsys.readouterr()
    check.side_effect = forge_client.Unavailable(reason)
    with pytest.raises(ValueError) as error:
        run("check", "main")
    assert "secret" not in str(error.value)
    assert not capsys.readouterr().out
