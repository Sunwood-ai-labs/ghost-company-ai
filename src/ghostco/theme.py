"""Export a site-scoped, CSS-only Chromium extension."""

import base64
import ctypes
import json
import os
import re
import stat
import struct
import sys
import tempfile
import zlib
from contextlib import suppress
from importlib.resources import files
from ipaddress import IPv4Address
from pathlib import Path

_MARKER = "__GHOST_WALLPAPER__"
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


def _scope(site: str) -> tuple[str, str]:
    # Parse a conservative ASCII subset without silently stripping URL controls.
    parsed = re.fullmatch(
        rf"(https?)://({_LABEL}(?:\.{_LABEL})*)(?::([0-9]{{1,5}}))?"
        r"((?:/[a-z0-9._~-]+)*/?)",
        site,
        re.ASCII | re.IGNORECASE,
    )
    if not parsed:
        raise ValueError("Invalid site URL")
    scheme, host, port, path = parsed.groups()
    scheme, host = scheme.lower(), host.lower()
    if len(host) > 253 or any(part in {".", ".."} for part in path.split("/")):
        raise ValueError("Invalid site host or path")
    # Chromium interprets numeric final labels as IPv4, including legacy spellings.
    if re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]*)", host.split(".")[-1]):
        IPv4Address(host)
    if scheme == "http" and host not in {"localhost", "127.0.0.1"}:
        raise ValueError("HTTP requires localhost or 127.0.0.1")
    default = 443 if scheme == "https" else 80
    number = int(port) if port else default
    if not 1 <= number <= 65535:
        raise ValueError("Invalid site port")
    origin = f"{scheme}://{host}"
    suffix = path.rstrip("/") + "/*"
    # Match patterns omit ports. Globs operate on the canonical serialized URL.
    authority = origin if number == default else f"{origin}:{number}"
    return origin + suffix, authority + suffix


def _publish(source: Path, output: Path) -> None:
    """Atomically publish without replacing even a racing empty directory."""
    if os.name == "nt":
        source.rename(output)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        # AT_FDCWD, RENAME_NOREPLACE
        result = libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(output), 1)
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        result = libc.renamex_np(os.fsencode(source), os.fsencode(output), 4)  # RENAME_EXCL
    else:
        raise OSError("Atomic no-replace directory rename unavailable")
    if result:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(output))


def export_theme(site: str, output: Path, css: str, image: bytes) -> None:
    """Write trusted stylesheet and PNG into a new directory under an existing parent."""
    match, glob = _scope(site)
    if _MARKER not in css:
        raise ValueError("Missing wallpaper placeholder")
    _validate_png(image)
    if ".." in output.parts:
        raise ValueError("Invalid output path")
    if os.path.lexists(output):
        raise FileExistsError(output)
    for parent in output.absolute().parents:
        info = parent.lstat()
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError("Output parent must not be a link")
    manifest = {
        "manifest_version": 3,
        "name": "Ghost Company の背景",
        "version": "1.0.0",
        "content_scripts": [{"matches": [match], "include_globs": [glob], "css": ["theme.css"]}],
    }
    uri = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
    files = {
        "theme.css": css.replace(_MARKER, uri),
        "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
    }
    stage = Path(tempfile.mkdtemp(dir=output.parent, prefix=".ghostco-"))
    created = []
    try:
        for name, content in files.items():
            path = stage / name
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                created.append(path)
                stream.write(content)
        _publish(stage, output)
    except BaseException:
        for path in created:
            with suppress(OSError):
                path.unlink()
        with suppress(OSError):
            stage.rmdir()
        raise


_LIMIT = 8 << 20


def _validate_png(data: bytes) -> None:
    """Check the PNG container before embedding a user-supplied, static tile."""
    invalid = "8 MiB 以下、各辺 4096 px 以下の静止画 PNG を指定してください。"
    if len(data) > _LIMIT or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(invalid)
    cursor = 8
    has_pixels = False
    for index in range(8192):
        if cursor + 12 > len(data):
            break
        size, tag = struct.unpack_from(">I4s", data, cursor)
        end = cursor + 8 + size
        if end + 4 > len(data) or tag in {b"acTL", b"fcTL", b"fdAT"}:
            break
        if zlib.crc32(data[cursor + 4 : end]) != struct.unpack_from(">I", data, end)[0]:
            break
        if index == 0:
            if tag != b"IHDR" or size != 13:
                break
            width, height = struct.unpack_from(">II", data, cursor + 8)
            if not (0 < width <= 4096 and 0 < height <= 4096):
                break
        elif tag == b"IHDR":
            break
        elif tag == b"IDAT" and size:
            has_pixels = True
        elif tag == b"IEND":
            if has_pixels and size == 0 and end + 4 == len(data):
                return
            break
        cursor = end + 4
    raise ValueError(invalid)


def create(site: str, output: Path, image: Path | None = None) -> None:
    root = files("ghostco.browser")
    css = root.joinpath("theme.css").read_text(encoding="utf-8")
    if image is None:
        tile = root.joinpath("ghost-office.png").read_bytes()
    else:
        if not image.is_file():
            raise ValueError("背景に使う PNG ファイルを指定してください。")
        with image.open("rb") as stream:
            tile = stream.read(_LIMIT + 1)
    try:
        export_theme(site, output, css, tile)
    except FileExistsError:
        raise ValueError(
            "既存の出力を保護するため、新しいフォルダー名を指定してください。"
        ) from None
