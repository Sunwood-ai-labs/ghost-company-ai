"""Check the pinned CLI status commands in a private home without starting a host."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

import pytest

from ghostco import native


def test_status_does_not_start_the_console(tmp_path, monkeypatch, capsys):
    home = tmp_path / "empty"
    home.mkdir()
    monkeypatch.setattr(native, "home_dir", lambda **kw: home)
    monkeypatch.setattr(native, "checked", lambda _: home / "runtime")
    assert native.main(["--profile", "demo", "console", "status"]) == 0
    assert capsys.readouterr().out == "stopped\n"
    assert not (home / "native" / "operator-demo").exists()


@pytest.mark.skipif(not os.getenv("GHOSTCO_NATIVE_LAB_HOME"), reason="dedicated runtime only")
def test_both_cli_names_report_identity_and_tree_without_dialogue():
    root = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    with tempfile.TemporaryDirectory(prefix="native-status-") as temp:
        base = Path(temp).resolve()
        env = native.environment(base)
        env["PATH"] = env["TEMP"]

        def observe(group, *words):
            run = subprocess.run(
                native.command(root, group, *words, "--json"),
                env=env,
                cwd=base,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=15,
                check=True,
            )
            assert not (base / "harness" / "host" / "host.json").exists()
            return json.loads(run.stdout)

        observe("ghost", "list")
        one = observe("ghost", "status")
        other = observe("agent", "status", "--all")
        assert one["identity"] == "default"
        assert "tree_format" in one and "node_count" in one
        assert other == {"count": 1, "identities": [one]}
