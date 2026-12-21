"""The standalone web plugin keeps the old header with no cover API dependency."""

import base64
import io
import struct
import tarfile

from ghostco import plugin


def test_packaged_channel_illustrations_are_distinct_and_wide():
    covers = plugin.channel_covers()
    assert set(covers) == {"welcome", "news", "lounge", "sales", "dev", "qa", "ops", "project"}
    assert len(set(covers.values())) == len(covers)
    for image in covers.values():
        assert image.startswith("data:image/webp;base64,")
        raw = base64.b64decode(image.split(",")[1], validate=True)
        assert raw[:4] == b"RIFF" and raw[8:16] == b"WEBPVP8X"
        assert 8 + struct.unpack_from("<I", raw, 4)[0] == len(raw)
        assert raw[20] & 0x10
        assert int.from_bytes(raw[24:27], "little") + 1 == 1200
        assert int.from_bytes(raw[27:30], "little") + 1 == 400


def test_only_server_package_includes_cover_gallery(tmp_path):
    def script(server):
        with tarfile.open(fileobj=io.BytesIO(plugin.bundle(server=server))) as archive:
            name = next(item for item in archive.getnames() if item.endswith("main.js"))
            return archive.extractfile(name).read()

    basic = script(None)
    assert b"data:image/webp;base64," not in basic
    server = tmp_path / "ghost-drive"
    header = bytearray(128)
    header[:7] = b"\x7fELF\x02\x01\x01"
    header[16] = 2
    header[18] = 62
    server.write_bytes(header)
    full = script(server)
    for url in plugin.channel_covers().values():
        assert full.count(url.encode("ascii")) == 1
