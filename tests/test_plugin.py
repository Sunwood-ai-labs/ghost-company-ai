"""The Web App plugin is a reproducible two-file bundle with no server executable."""

import base64
import io
import json
import tarfile
from importlib.resources import files

import pytest

from ghostco.plugin import ID, bundle, export


def test_manifest_and_offline_script():
    data = bundle()
    assert data == bundle()
    with tarfile.open(mode="r:gz", fileobj=io.BytesIO(data)) as tar:
        assert tar.getnames() == [ID + "/plugin.json", ID + "/webapp/dist/main.js"]
        manifest = json.load(tar.extractfile(ID + "/plugin.json"))
        assert manifest["id"] == ID and "server" not in manifest
        script = tar.extractfile(ID + "/" + manifest["webapp"]["bundle_path"]).read().decode()
        assert "registerChannelHeaderButtonAction" in script and "registerMainMenuAction" in script
        assert "window.registerPlugin(" in script and ID in script
        assert (
            base64.b64encode(
                files("ghostco.browser").joinpath("ghost-office.png").read_bytes()
            ).decode()
            in script
        )
        assert "__GHOST_" not in script
        for forbidden in (
            "document.cookie",
            "localStorage",
            "fetch(",
            "XMLHttpRequest",
            "WebSocket",
            "/api/v4",
            "innerHTML",
        ):
            assert forbidden not in script
        assert "https://github.com/Sunwood-ai-labs/ghost-company-ai/" in script
        assert "127.0.0.1" not in script


def test_plugin_export_preserves_user_output(tmp_path):
    path = tmp_path / "ghost.tar.gz"
    export(path)
    assert path.read_bytes() == bundle()
    with pytest.raises(FileExistsError):
        export(path)
