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
def test_distinct_roles(tmp_path, monkeypatch, capsys):
    target = tmp_path / "icons"
    monkeypatch.setattr("sys.argv", ["ghostco", "avatars", str(target)])
    assert cli.main() == 0
    message = capsys.readouterr().out
    assert "社長" in message and "アイコン5点" in message
    assert {p.name for p in target.iterdir()} == {
        "ceo.png",
        "coordinator.png",
        "research.png",
        "dev.png",
        "qa.png",
    }
    files = {p.read_bytes() for p in target.iterdir()}
    assert len(files) == 5
    for data in files:
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", data[16:24]) == (256, 256)


def test_company_icons_use_the_same_distinct_local_symbols_as_the_export():
    import base64
    import io
    import tarfile
    from xml.etree import ElementTree

    from ghostco.avatars import badges
    from ghostco.plugin import bundle

    sources = badges()
    assert set(sources) == {"ceo", "coordinator", "research", "dev", "qa"}
    assert len(set(sources.values())) == 5
    with tarfile.open(fileobj=io.BytesIO(bundle()), mode="r:gz") as plugin:
        main = plugin.extractfile(
            next(n for n in plugin.getnames() if n.endswith("/main.js"))
        ).read()
    for role, value in sources.items():
        assert value.encode() in main and value.startswith("data:image/svg+xml;base64,")
        svg = ElementTree.fromstring(base64.b64decode(value.split(",", 1)[1], validate=True))
        assert svg.tag.endswith("}svg") and "viewBox" in svg.attrib
        bodies = svg.findall("{*}use")
        assert bodies and all(use.get("href") == "#body" for use in bodies)
        crown = svg.find(".//*[@id='ceo-crown']")
        assert (crown is not None) == (role == "ceo")
