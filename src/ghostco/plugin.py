"""Package the Mattermost Web App with an optional versioned drive service."""

import base64
import gzip
import hashlib
import io
import json
import struct
import tarfile
import zlib
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path

from .avatars import badges

ID = "ai.sunwood.ghost-company"


def diagram_frame() -> bytes:
    """Authorize only the two bundled scripts. User text arrives over postMessage."""
    root = files("ghostco.browser")
    library = gzip.decompress(root.joinpath("vendor/mermaid.min.js.gz").read_bytes())
    runner = root.joinpath("diagram-frame.js").read_text("utf-8").encode()
    scripts = (library, runner)
    if any(b"</script" in part.lower() or b"<!--" in part for part in scripts):
        raise ValueError("Unexpected script boundary in the diagram bundle")
    hashes = " ".join(
        "'sha256-" + base64.b64encode(hashlib.sha256(s).digest()).decode() + "'" for s in scripts
    )
    policy = (
        f"default-src 'none'; script-src {hashes}; style-src 'unsafe-inline'; "
        "connect-src 'none'; object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'"
    )
    head = (
        '<!doctype html><html lang="ja"><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
        "<style>body{margin:4px;text-align:center}svg{vertical-align:middle}</style><body>"
    )
    return (
        head.encode()
        + b"".join(b"<script>" + part + b"</script>" for part in scripts)
        + b"</body></html>"
    )


def _check_chunks(data: bytes) -> None:
    """Check every PNG chunk, including its CRC, before embedding a local override."""
    at, seen = 8, False
    for _ in range(len(data) // 12):
        if at + 12 > len(data):
            break
        size, name = struct.unpack_from(">I4s", data, at)
        end = at + size + 8
        if (
            end + 4 > len(data)
            or zlib.crc32(data[at + 4 : end]) != struct.unpack_from(">I", data, end)[0]
        ):
            break
        if name == b"IEND":
            if size == 0 and seen and end + 4 == len(data):
                return
            break
        if name == b"IHDR" and at != 8:
            break
        seen |= name == b"IDAT" and size > 0
        at = end + 4
    raise ValueError("PNG のデータが破損しています。")


def brand_assets(folder: Path | None) -> dict[str, str]:
    """Use distinct artwork for the system icon and transparent channel illustration."""
    if folder is None:
        root = files("ghostco.browser")
        return {
            key: "data:image/"
            + mime
            + ";base64,"
            + base64.b64encode(root.joinpath(filename).read_bytes()).decode("ascii")
            for key, filename, mime in [
                ("system", "ghost-system.svg", "svg+xml"),
                ("channel", "ghost-channel.png", "png"),
            ]
        }
    pair = {}
    for name in ("system", "channel"):
        path = folder / f"{name}.png"
        if path.is_symlink() or path.stat().st_size > 2_500_000:
            raise ValueError("画像の保存場所とサイズを確認してください。")
        raw = path.read_bytes()
        if (
            not raw.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR")
            or len(raw) < 45
            or not raw.endswith(b"\0\0\0\0IEND\xaeB`\x82")
        ):
            raise ValueError("画像は PNG で用意してください。")
        _check_chunks(raw)
        w, h = struct.unpack(">II", raw[16:24])
        if not (
            128 <= w <= 4096
            and 64 <= h <= 4096
            and (w == h if name == "system" else w == 3 * h or w * 174 == h * 900)
        ):
            raise ValueError(
                "アイコンは正方形、チャンネルは3対1または900対174の画像を用意してください。"
            )
        pair[name] = "data:image/png;base64," + base64.b64encode(raw).decode()
    return pair


def channel_covers() -> dict[str, str]:
    """Package the shared, transparent channel illustrations without remote fetches."""
    root = files("ghostco.browser")
    names = ("welcome", "news", "lounge", "sales", "dev", "qa", "ops", "project")
    return {
        name: "data:image/webp;base64,"
        + base64.b64encode(root.joinpath(f"cover-{name}.webp").read_bytes()).decode("ascii")
        for name in names
    }


def bundle(*, brand_dir: Path | None = None, server: Path | None = None) -> bytes:
    """Make a reproducible Mattermost plugin from the installed distribution."""
    root = files("ghostco.browser")
    css = root.joinpath("theme.css").read_text("utf-8")
    image = base64.b64encode(root.joinpath("ghost-office.png").read_bytes()).decode("ascii")
    js = root.joinpath("plugin.js").read_text("utf-8")
    workspace = "\n".join(
        root.joinpath(name).read_text("utf-8")
        for name in (
            "workspace.js",
            "skills.js",
            "portal.js",
            "departments.js",
            "department-menu.js",
            "brand.js",
            *(("cover-api.js", "cover-file.js", "covers.js") if server else ()),
            "agenda.js",
            "plans.js",
            "periods.js",
            "plan-fields.js",
            "calendar.js",
            "drive-api.js",
            "drive.js",
            "commands.js",
            "sidebar.js",
            "vendor/ghost-client.js",
        )
    )
    menu = root.joinpath("menu.css").read_text("utf-8")
    skin = root.joinpath("workspace.css").read_text("utf-8")
    skin += "\n" + root.joinpath("portal.css").read_text("utf-8")
    skin += "\n" + root.joinpath("calendar.css").read_text("utf-8")
    skin += "\n" + root.joinpath("drive.css").read_text("utf-8")
    rich = "\n".join(
        root.joinpath(name).read_text("utf-8")
        for name in ("rich.js", "replies.js", "sysml.js", "diagrams.js")
    )
    skin += "\n" + root.joinpath("diagrams.css").read_text("utf-8")
    skin += "\n" + root.joinpath("brand.css").read_text("utf-8")
    skin += "\n" + root.joinpath("covers.css").read_text("utf-8")
    skin += "\n" + root.joinpath("sidebar.css").read_text("utf-8")
    logo = base64.b64encode(root.joinpath("ghost-company.svg").read_bytes()).decode("ascii")
    frame = diagram_frame()
    frame_name = "diagram-" + hashlib.sha256(frame).hexdigest()[:24] + ".html"
    source = (
        js.replace("__GHOST_ID__", json.dumps(ID))
        .replace(
            "__GHOST_CSS__",
            json.dumps(css.replace("__GHOST_WALLPAPER__", "data:image/png;base64," + image)),
        )
        .replace("__GHOST_MENU__", json.dumps(menu + "\n" + skin))
        .replace("__GHOST_LANGUAGE__", root.joinpath("language.js").read_text("utf-8"))
        .replace("__GHOST_WORKSPACE__", workspace)
        .replace("__GHOST_BADGES__", json.dumps(badges()))
        .replace("__GHOST_RICH__", rich)
        .replace("__GHOST_FRAME__", json.dumps(frame_name))
        .replace(
            "__GHOST_IDENTITY__",
            json.dumps({**brand_assets(brand_dir), "covers": channel_covers() if server else None}),
        )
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
    binaries = []
    if server is not None:
        if (
            server.is_symlink()
            or not server.is_file()
            or not 64 <= server.stat().st_size <= 64 * 1024 * 1024
        ):
            raise ValueError("Check the Linux server binary")
        binary = server.read_bytes()
        if (
            binary[:7] != b"\x7fELF\x02\x01\x01"
            or binary[18:20] != b"\x3e\x00"
            or binary[16:18] not in {b"\x02\x00", b"\x03\x00"}
        ):
            raise ValueError("Expected a Linux amd64 executable")
        name = "server/dist/ghost-drive"
        manifest["server"] = {"executables": {"linux-amd64": name}}
        binaries.append((name, binary))
    result = io.BytesIO()
    with (
        gzip.GzipFile(mode="wb", fileobj=result, mtime=0) as packed,
        tarfile.open(mode="w", fileobj=packed) as archive,
    ):
        for name, data in (
            ("plugin.json", json.dumps(manifest).encode()),
            (manifest["webapp"]["bundle_path"], source.encode()),
            ("webapp/dist/" + frame_name, frame),
            *binaries,
        ):
            entry = tarfile.TarInfo(f"{ID}/{name}")
            entry.size = len(data)
            entry.mode = 0o755 if name.startswith("server/") else 0o644
            archive.addfile(entry, io.BytesIO(data))
    return result.getvalue()


def export(path: Path, *, brand_dir: Path | None = None, server: Path | None = None) -> None:
    data = bundle(brand_dir=brand_dir, server=server)
    with path.open("xb") as output:
        output.write(data)
