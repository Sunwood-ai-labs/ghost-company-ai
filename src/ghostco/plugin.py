"""Build the Ghost Company Mattermost Web App plugin without server code."""

import base64
import gzip
import hashlib
import io
import json
import tarfile
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path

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


def bundle() -> bytes:
    """Make a reproducible Mattermost plugin from the installed distribution."""
    root = files("ghostco.browser")
    css = root.joinpath("theme.css").read_text("utf-8")
    image = base64.b64encode(root.joinpath("ghost-office.png").read_bytes()).decode("ascii")
    js = root.joinpath("plugin.js").read_text("utf-8")
    workspace = root.joinpath("workspace.js").read_text("utf-8")
    menu = root.joinpath("menu.css").read_text("utf-8")
    skin = root.joinpath("workspace.css").read_text("utf-8")
    rich = "\n".join(
        root.joinpath(name).read_text("utf-8") for name in ("rich.js", "sysml.js", "diagrams.js")
    )
    skin += "\n" + root.joinpath("diagrams.css").read_text("utf-8")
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
        .replace("__GHOST_WORKSPACE__", workspace)
        .replace("__GHOST_RICH__", rich)
        .replace("__GHOST_FRAME__", json.dumps(frame_name))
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
            ("webapp/dist/" + frame_name, frame),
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
