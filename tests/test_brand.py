"""The two brand images travel together in the plugin or the build is rejected."""

import base64
import io
import struct
import tarfile
import zlib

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


def test_brand_pair(tmp_path):
    icon = png(128, 128)
    cover = png(900, 174)
    (tmp_path / "system.png").write_bytes(icon)
    (tmp_path / "channel.png").write_bytes(cover)
    data = bundle(brand_dir=tmp_path)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        js = tar.extractfile(ID + "/webapp/dist/main.js").read()
        assert base64.b64encode(icon) in js and base64.b64encode(cover) in js
        assert b"gc-channel-art" in js
        assert str(tmp_path).encode() not in js


@pytest.mark.parametrize("cover", [None, b"not a PNG", png(120, 120), png(900, 174)[:-6]])
def test_invalid_cover_fails_before_output(tmp_path, cover):
    (tmp_path / "system.png").write_bytes(png(128, 128))
    if cover:
        (tmp_path / "channel.png").write_bytes(cover)
    with pytest.raises((ValueError, FileNotFoundError)):
        bundle(brand_dir=tmp_path)
