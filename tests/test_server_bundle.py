"""Recognize the opt-in server artifact and preserve UI-only exports."""

import io
import json
import tarfile

import pytest

from ghostco.plugin import ID, bundle, export


def test_server_plugin(tmp_path):
    server = tmp_path / "drive"
    out = tmp_path / "bundle.tar.gz"
    raw = b"\x7fELF\x02\x01\x01" + bytes(9) + b"\x02\x00\x3e\x00" + bytes(80)
    server.write_bytes(raw)
    export(out, server=server)
    with tarfile.open(fileobj=io.BytesIO(out.read_bytes()), mode="r:gz") as t:
        config = json.load(t.extractfile(ID + "/plugin.json"))
        target = config["server"]["executables"]["linux-amd64"]
        assert t.getmember(ID + "/" + target).mode == 0o755
        assert t.extractfile(ID + "/" + target).read() == raw
        assert len(t.getmembers()) == 4 and config["id"] == ID
    assert bundle(server=server) == out.read_bytes()


@pytest.mark.parametrize("data", [b"BAD", b"\x7fELF" + bytes(80), b"MZ" + bytes(72)])
def test_server_wrong_platform(tmp_path, data):
    server = tmp_path / "binary"
    server.write_bytes(data)
    with pytest.raises(ValueError):
        bundle(server=server)
