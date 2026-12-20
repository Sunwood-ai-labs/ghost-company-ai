"""Build the Ghost Company Mattermost Web App plugin without server code."""

import base64
import gzip
import io
import json
import struct
import tarfile
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path

ID = "ai.sunwood.ghost-company"


def brand_assets(folder: Path | None) -> dict[str, str] | None:
    """Read only a matching square icon and wide banner, never the rest of the folder."""
    if not folder:
        return None
    pair = {}
    for name in ("system", "channel"):
        path = folder / f"{name}.png"
        if path.is_symlink() or path.stat().st_size > 1_000_000:
            raise ValueError("画像の保存場所とサイズを確認してください。")
        raw = path.read_bytes()
        if (
            not raw.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
            or len(raw) < 45
            or not raw.endswith(b"\0\0\0\0IEND\xaeB`\x82")
        ):
            raise ValueError("画像は PNG で用意してください。")
        w, h = struct.unpack(">II", raw[16:24])
        if not (
            128 <= w <= 4096
            and 64 <= h <= 4096
            and (w == h if name == "system" else w * 174 == h * 900)
        ):
            raise ValueError("アイコンは正方形、チャンネルは900対174の画像を用意してください。")
        pair[name] = "data:image/png;base64," + base64.b64encode(raw).decode()
    return pair


def bundle(*, brand_dir: Path | None = None) -> bytes:
    """Make a reproducible Mattermost plugin from the installed distribution."""
    root = files("ghostco.browser")
    css = root.joinpath("theme.css").read_text("utf-8")
    image = base64.b64encode(root.joinpath("ghost-office.png").read_bytes()).decode("ascii")
    js = root.joinpath("plugin.js").read_text("utf-8")
    workspace = root.joinpath("workspace.js").read_text("utf-8")
    workspace += "\n" + root.joinpath("brand.js").read_text("utf-8")
    menu = root.joinpath("menu.css").read_text("utf-8")
    skin = root.joinpath("workspace.css").read_text("utf-8")
    skin += "\n" + root.joinpath("brand.css").read_text("utf-8")
    logo = base64.b64encode(root.joinpath("ghost-company.svg").read_bytes()).decode("ascii")
    source = (
        js.replace("__GHOST_ID__", json.dumps(ID))
        .replace(
            "__GHOST_CSS__",
            json.dumps(css.replace("__GHOST_WALLPAPER__", "data:image/png;base64," + image)),
        )
        .replace("__GHOST_MENU__", json.dumps(menu + "\n" + skin))
        .replace("__GHOST_WORKSPACE__", workspace)
        .replace("__GHOST_IDENTITY__", json.dumps(brand_assets(brand_dir)))
        .replace("__GHOST_LOGO__", json.dumps("data:image/svg+xml;base64," + logo))
    )
    manifest = {
        "id": ID,
        "name": "Ghost Company",
        "description": "Assign work, find active threads and review changes in Ghost Company.",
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


def export(path: Path, *, brand_dir: Path | None = None) -> None:
    data = bundle(brand_dir=brand_dir)
    with path.open("xb") as output:
        output.write(data)
