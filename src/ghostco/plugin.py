"""Build the Ghost Company Mattermost Web App plugin without server code."""

import base64
import gzip
import io
import json
import tarfile
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path

ID = "ai.sunwood.ghost-company"


def bundle() -> bytes:
    """Make a reproducible Mattermost plugin from the installed distribution."""
    root = files("ghostco.browser")
    css = root.joinpath("theme.css").read_text("utf-8")
    image = base64.b64encode(root.joinpath("ghost-office.png").read_bytes()).decode("ascii")
    js = root.joinpath("plugin.js").read_text("utf-8")
    source = (
        js.replace("__GHOST_ID__", json.dumps(ID))
        .replace(
            "__GHOST_CSS__",
            json.dumps(css.replace("__GHOST_WALLPAPER__", "data:image/png;base64," + image)),
        )
        .replace("__GHOST_MENU__", json.dumps(root.joinpath("menu.css").read_text("utf-8")))
    )
    manifest = {
        "id": ID,
        "name": "Ghost Company",
        "description": "An illustrated chat background and a guide to the AI team.",
        "version": version("ghost-company-ai"),
        "min_server_version": "10.11.0",
        "webapp": {"bundle_path": "webapp/dist/main.js"},
    }
    result = io.BytesIO()
    with (
        gzip.GzipFile(mode="wb", fileobj=result, mtime=0) as packed,
        tarfile.open(mode="w", fileobj=packed) as archive,
    ):
        for name, data in (
            ("plugin.json", json.dumps(manifest).encode()),
            (manifest["webapp"]["bundle_path"], source.encode()),
        ):
            entry = tarfile.TarInfo(f"{ID}/{name}")
            entry.size = len(data)
            entry.mode = 0o644
            archive.addfile(entry, io.BytesIO(data))
    return result.getvalue()


def export(path: Path) -> None:
    data = bundle()
    with path.open("xb") as output:
        output.write(data)
