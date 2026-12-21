"""Keep external client updates inside the selected local operator profile."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from ghostco import native


def setup_profile(monkeypatch, tmp_path):
    home = tmp_path / "dedicated"
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "config.toml").write_text("# keep\n", encoding="utf8")
    monkeypatch.setenv("GROK_HOME", str(shared))
    monkeypatch.setenv("XAI_API_KEY", "test-marker")
    monkeypatch.setattr(native, "home_dir", lambda **_: home)
    monkeypatch.setattr(native, "checked", lambda _: tmp_path / "runtime")
    return home / "native", shared


@pytest.mark.parametrize(
    "args",
    [
        ["run", "ghost", "list"],
        ["script", str(Path(__file__).resolve())],
        ["console", "serve"],
    ],
)
def test_only_operator_children_get_the_scoped_home(monkeypatch, tmp_path, args):
    base, shared = setup_profile(monkeypatch, tmp_path)
    seen = []

    def spawn(_args, *, cwd, env, **kwargs):
        seen.append((cwd, env.get("GROK_HOME")))
        assert "XAI_API_KEY" not in env and str(shared) not in env.values()
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(native.subprocess, "run", spawn)
    assert native.main(args) == 0
    assert native.main(["--profile", "sales", *args]) == 0
    for index, folder in enumerate((base / "operator", base / "operator-sales")):
        assert seen[index] == (folder.resolve(), str(folder.resolve() / ".grok"))
        assert not (folder / ".grok").exists()
    assert "GROK_HOME" not in native.environment(tmp_path / "dm")
    assert os.environ["GROK_HOME"] == str(shared)
    assert (shared / "config.toml").read_text(encoding="utf8") == "# keep\n"


@pytest.mark.parametrize("part", [".grok", ".grok/bin", ".grok/config.toml"])
def test_redirected_install_paths_prevent_launch(monkeypatch, tmp_path, part, capsys):
    base, shared = setup_profile(monkeypatch, tmp_path)
    link = base / "operator" / part
    link.parent.mkdir(parents=True)
    if part.endswith("toml"):
        os.link(shared / "config.toml", link)
    else:
        try:
            link.symlink_to(shared, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            import _winapi

            _winapi.CreateJunction(str(shared), str(link))
    monkeypatch.setattr(native.subprocess, "run", lambda *a, **kw: pytest.fail("started"))
    assert native.main(["run", "ghost", "list"]) == 1
    output = capsys.readouterr()
    assert output.err and str(shared) not in output.err and not output.out
    assert (shared / "config.toml").read_bytes().strip() == b"# keep"


@pytest.mark.skipif(not os.getenv("GHOSTCO_NATIVE_LAB_HOME"), reason="requires pinned native lab")
def test_real_operator_script_writes_only_inside_each_selected_home(monkeypatch, tmp_path):
    root = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    base, shared = setup_profile(monkeypatch, tmp_path)
    monkeypatch.setattr(native, "checked", lambda _: root)
    script = tmp_path / "confirm.py"
    script.write_text(
        """import json, os, sys
from pathlib import Path
home = Path(os.environ["GROK_HOME"])
assert home == Path.cwd() / ".grok" and home.parent == Path(os.environ["HOME"])
assert "XAI_API_KEY" not in os.environ
home.mkdir()
(home / "fixture.json").write_text(json.dumps(sys.argv[1]))
""",
        encoding="utf8",
    )
    for profile in ("sales", "dev"):
        assert native.main(["--profile", profile, "script", str(script), profile]) == 0
    for profile in ("sales", "dev"):
        saved = base / f"operator-{profile}" / ".grok" / "fixture.json"
        assert json.loads(saved.read_text()) == profile
    assert sorted(f.name for f in shared.iterdir()) == ["config.toml"]
