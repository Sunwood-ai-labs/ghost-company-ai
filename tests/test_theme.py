import base64
import json
from importlib.resources import files

import pytest

from ghostco.theme import export_theme

PNG = files("ghostco.browser").joinpath("ghost-office.png").read_bytes()
CSS = "a{background:url(__GHOST_WALLPAPER__)}"
SITE = "https://chat.example"


@pytest.mark.parametrize(
    ("site", "match", "glob"),
    [
        (SITE, SITE + "/*", SITE + "/*"),
        (SITE + ":443/", SITE + "/*", SITE + "/*"),
        (SITE + "/mm", SITE + "/mm/*", SITE + "/mm/*"),
        (SITE + ":9443/mm/team/", SITE + "/mm/team/*", SITE + ":9443/mm/team/*"),
        ("http://localhost:80", "http://localhost/*", "http://localhost/*"),
        ("http://127.0.0.1:8065", "http://127.0.0.1/*", "http://127.0.0.1:8065/*"),
    ],
)
def test_export(tmp_path, site, match, glob):
    out = tmp_path / "extension"
    export_theme(site, out, CSS * 2, PNG)
    assert {f.name for f in out.iterdir()} == {"manifest.json", "theme.css"}
    assert json.loads((out / "manifest.json").read_text("utf-8")) == {
        "manifest_version": 3,
        "version": "1.0.0",
        "name": "Ghost Company の背景",
        "content_scripts": [{"matches": [match], "include_globs": [glob], "css": ["theme.css"]}],
    }
    uri = "data:image/png;base64," + base64.b64encode(PNG).decode()
    assert (out / "theme.css").read_text("utf-8") == CSS.replace("__GHOST_WALLPAPER__", uri) * 2


@pytest.mark.parametrize(
    "site",
    [
        "http://chat.example",
        "http://localhost.example",
        "http://127.1",
        "ftp://localhost",
        "https://user:pass@chat.example",
        "https://*.example",
        "https://例.example",
        "https://",
        "https://.example",
        "https://chat:0",
        "https://chat:65536",
        "https://chat:",
        SITE + "/a/../b",
        SITE + "/.",
        SITE + "/%2e%2e",
        SITE + "/a\\b",
        SITE + "/a*",
        SITE + "/a?",
        SITE + "/a#x",
        SITE + "/a[bc]",
        SITE + "/a\nb",
        SITE + "//a",
    ],
)
def test_bad_site(tmp_path, site):
    with pytest.raises(ValueError):
        export_theme(site, tmp_path / "extension", CSS, PNG)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("css,image", [("", PNG), (CSS, b"bad"), (CSS, PNG + bytes(8 << 20))])
def test_bad_assets(tmp_path, css, image):
    with pytest.raises(ValueError):
        export_theme(SITE, tmp_path / "extension", css, image)
    assert not list(tmp_path.iterdir())


def test_existing(tmp_path):
    out = tmp_path / "extension"
    out.mkdir()
    with pytest.raises(FileExistsError):
        export_theme(SITE, out, CSS, PNG)
    assert not list(out.iterdir())
    file = out / "theme.css"
    file.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        export_theme(SITE, file, CSS, PNG)
    assert file.read_bytes() == b"original"


def test_link(tmp_path):
    link = tmp_path / "link"
    missing = tmp_path / "missing"
    missing.mkdir()
    _directory_link(link, missing)
    missing.rmdir()
    with pytest.raises(FileExistsError):
        export_theme(SITE, link, CSS, PNG)
    assert link in tmp_path.iterdir() and not link.exists()


def test_competing_output(tmp_path, monkeypatch):
    from ghostco import theme

    out = tmp_path / "extension"
    publish = theme._publish

    def race(stage, target):
        assert not target.exists()
        assert {file.name for file in stage.iterdir()} == {"manifest.json", "theme.css"}
        target.mkdir()
        publish(stage, target)

    monkeypatch.setattr(theme, "_publish", race)
    with pytest.raises(FileExistsError):
        export_theme(SITE, out, CSS, PNG)
    assert list(tmp_path.iterdir()) == [out]
    assert not list(out.iterdir())


def _directory_link(link, real):
    import sys

    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(real), str(link))
    else:
        link.symlink_to(real, target_is_directory=True)


def test_linked_parent(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "alias"
    _directory_link(link, real)
    with pytest.raises(FileExistsError):
        export_theme(SITE, link, CSS, PNG)
    with pytest.raises(ValueError):
        export_theme(SITE, link / "extension", CSS, PNG)
    assert not list(real.iterdir())


def test_cli_exports_the_shipped_tile(tmp_path, monkeypatch, capsys):
    import sys

    from ghostco.cli import main

    dest = tmp_path / "extension"
    monkeypatch.setattr(sys, "argv", ["ghostco", "theme", "--site", SITE, "--output", str(dest)])
    assert main() == 0
    assert "拡張機能" in capsys.readouterr().out
    image = files("ghostco.browser").joinpath("ghost-office.png").read_bytes()
    css = (dest / "theme.css").read_text("utf-8")
    assert base64.b64encode(image).decode() in css and "https://" not in css
    assert "#postListScrollContainer" in css and "#threadViewerScrollContainer" in css
    assert "forced-colors: none" in css and "prefers-contrast: no-preference" in css
    assert main() == 2
    assert (dest / "theme.css").read_text("utf-8") == css


@pytest.mark.parametrize("payload", [b"junk", PNG[:32], PNG + b"</style>", PNG + b"x" * (8 << 20)])
def test_cli_rejects_invalid_local_image(payload, tmp_path, monkeypatch):
    import sys

    from ghostco.cli import main

    source = tmp_path / "input.png"
    source.write_bytes(payload)
    dest = tmp_path / "theme"
    monkeypatch.setattr(
        sys,
        "argv",
        ["ghostco", "theme", "--site", SITE, "--output", str(dest), "--image", str(source)],
    )
    assert main() == 2
    assert not dest.exists()
