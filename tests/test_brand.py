"""The two brand images travel together in the plugin or the build is rejected."""

import base64
import io
import struct
import tarfile
import zlib
from importlib.resources import files

import pytest

from ghostco.plugin import ID, bundle


def png(w, h):
    def chunk(kind, body):
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\0" + b"\xff\xff\xff" * w) * h))
        + chunk(b"IEND", b"")
    )


def test_default_bundle_includes_both_illustrations():
    with tarfile.open(fileobj=io.BytesIO(bundle()), mode="r:gz") as tar:
        js = tar.extractfile(ID + "/webapp/dist/main.js").read()
    system = files("ghostco.browser").joinpath("ghost-system.svg").read_bytes()
    channel = files("ghostco.browser").joinpath("ghost-channel.png").read_bytes()
    assert b"data:image/svg+xml;base64," + base64.b64encode(system) in js
    assert b"data:image/png;base64," + base64.b64encode(channel) in js
    width, height, depth, kind = struct.unpack(">IIBB", channel[16:26])
    assert width == height * 3 and width >= 1800 and (depth, kind) == (8, 6)


@pytest.mark.parametrize("size", [(900, 174), (900, 300)])
def test_brand_pair(tmp_path, size):
    icon = png(128, 128)
    cover = png(*size)
    (tmp_path / "system.png").write_bytes(icon)
    (tmp_path / "channel.png").write_bytes(cover)
    data = bundle(brand_dir=tmp_path)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        js = tar.extractfile(ID + "/webapp/dist/main.js").read()
        assert base64.b64encode(icon) in js and base64.b64encode(cover) in js
        assert b"gc-channel-art" in js
        assert str(tmp_path).encode() not in js


def corrupt_png():
    data = bytearray(png(900, 174))
    data[45] ^= 1
    return bytes(data)


@pytest.mark.parametrize(
    "cover", [None, b"not a PNG", png(120, 120), png(900, 174)[:-6], corrupt_png()]
)
def test_invalid_cover_fails_before_output(tmp_path, cover):
    (tmp_path / "system.png").write_bytes(png(128, 128))
    if cover:
        (tmp_path / "channel.png").write_bytes(cover)
    with pytest.raises((ValueError, FileNotFoundError)):
        bundle(brand_dir=tmp_path)
