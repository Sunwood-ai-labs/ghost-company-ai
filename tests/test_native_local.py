"""Local operator model enrollment must not switch an existing route or start a host."""

import json
import os
import shutil
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from ghostco import native, ollama_identity

ORIGIN = "http://127.0.0.1:11434"
TAG = {"name": "desk:4b", "size": 2048, "digest": "ab" * 32}


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com:11434",
        "http://127.0.0.1:0",
        "http://127.0.0.1:11434/",
        "https://127.0.0.1:11434",
    ],
)
def test_only_loopback(url, monkeypatch):
    import asyncio

    tags = AsyncMock()
    monkeypatch.setattr(ollama_identity, "_tags", tags)
    with pytest.raises(ValueError):
        asyncio.run(ollama_identity.fingerprint("desk:4b", base=url))
    tags.assert_not_called()


@pytest.mark.skipif(not os.getenv("GHOSTCO_NATIVE_LAB_HOME"), reason="needs pinned SDK")
def test_enrollment(tmp_path, monkeypatch):
    root = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    home = tmp_path / "company"
    home.mkdir(mode=0o700)
    (home / "native").mkdir(mode=0o700)
    shutil.copytree(root, home / "native/runtime")
    monkeypatch.setenv("GHOSTCO_HOME", str(home))
    monkeypatch.delenv("NEKOSHIFT_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    tags = AsyncMock(return_value=[TAG])
    monkeypatch.setattr(ollama_identity, "_tags", tags)
    page = home / "native/operator/harness"
    models = page / "models.json"
    args = ["local", "desk:4b", "--origin", ORIGIN]
    assert native.main(args) == 0
    tags.assert_awaited_once_with(ORIGIN)
    data = json.loads(models.read_text(encoding="utf-8"))
    assert len(data) == 1
    assert data[0]["model"] == "desk:4b" and data[0]["base_url"] == ORIGIN + "/v1"
    assert data[0]["provider"] == "ollama" and data[0]["enabled"]
    data[0]["name"] = "Preserve my name"
    data.append({**data[0], "model": "other:3b", "name": "Backup"})
    models.write_text(json.dumps(data), encoding="utf-8")
    saved = models.read_bytes()
    assert native.main(args) == 0
    assert native.main(["local", "missing:4b", "--origin", ORIGIN]) == 1
    tags.return_value = [{**TAG, "remote_host": "example.invalid"}]
    assert native.main(args) == 1
    tags.return_value = [TAG]
    assert native.main(["local", "desk:4b", "--origin", "http://127.0.0.1:11111"]) == 1
    assert models.read_bytes() == saved
    data[0]["enabled"] = False
    models.write_text(json.dumps(data), encoding="utf-8")
    assert native.main(args) == 1
    assert json.loads(models.read_text(encoding="utf-8")) == data
    assert not (page / "config.toml").exists()
    assert not (page / "host/host.json").exists()
    assert not (home / "data").exists()
