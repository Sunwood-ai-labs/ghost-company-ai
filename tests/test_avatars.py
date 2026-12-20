import asyncio
import os
import struct

import pytest

from ghostco import cli


def test_output_is_local_and_exclusive(tmp_path):
    from ghostco.avatars import export

    target = tmp_path / "icons"
    target.mkdir()
    (target / "dev.png").write_bytes(b"existing")
    with pytest.raises(ValueError):
        asyncio.run(export(target))
    assert (target / "dev.png").read_bytes() == b"existing"
    assert cli.parser().parse_args(["avatars", str(target)]).output == target


@pytest.mark.skipif(os.getenv("GHOSTCO_TEST_CHROMIUM") != "1", reason="opt-in Chromium")
def test_distinct_roles(tmp_path):
    from ghostco.avatars import export

    target = tmp_path / "icons"
    asyncio.run(export(target))
    assert {p.name for p in target.iterdir()} == {
        "coordinator.png",
        "research.png",
        "dev.png",
        "qa.png",
    }
    files = {p.read_bytes() for p in target.iterdir()}
    assert len(files) == 4
    for data in files:
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", data[16:24]) == (256, 256)
