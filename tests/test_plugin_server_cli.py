"""Exercise both plugin formats through the installed Python CLI entry point."""

import json
import subprocess
import sys
import tarfile
from importlib.resources import files

import pytest

from ghostco.plugin import ID, channel_covers


def run_plugin(output, *args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "ghostco", "plugin", "--output", output, *args],
        check=False,
        capture_output=True,
        timeout=15,
    )


def test_server_and_browser_archives(tmp_path):
    # Synthetic ELF header for packaging tests only. Never execute this fixture.
    data = bytearray(64)
    data[:7] = b"\x7fELF\x02\x01\x01"
    data[16:20] = b"\x02\x00\x3e\x00"
    data.extend(b"ghost-drive\x00\xff")
    server = tmp_path / "drive server"
    server.write_bytes(data)
    full = tmp_path / "full.tar.gz"
    browser = tmp_path / "browser.tar.gz"
    for path, args in [(full, ("--server", server)), (browser, ())]:
        result = run_plugin(path, *args)
        assert result.returncode == 0, result.stderr

    with tarfile.open(full, "r:gz") as package, tarfile.open(browser, "r:gz") as web:
        manifest = f"{ID}/plugin.json"
        meta = json.load(package.extractfile(manifest))
        assert meta["id"] == ID
        executable = "server/dist/ghost-drive"
        assert meta.pop("server") == {"executables": {"linux-amd64": executable}}
        assert meta == json.load(web.extractfile(manifest))
        assert "server" not in meta
        assert meta["webapp"]["bundle_path"] == "webapp/dist/main.js"
        member = f"{ID}/{executable}"
        assert package.getnames() == [*web.getnames(), member]
        assert package.getmember(member).isfile()
        assert package.getmember(member).mode == 0o755
        assert package.extractfile(member).read() == data
        for name in web.getnames():
            assert not name.startswith(f"{ID}/server/")
            assert web.getmember(name).mode == package.getmember(name).mode == 0o644
            if name != manifest:
                full_bytes = package.extractfile(name).read()
                if name == f"{ID}/webapp/dist/main.js":
                    # The server build alone carries the gallery and its channel API.
                    browser_files = files("ghostco.browser")
                    for section in ("cover-api.js", "cover-file.js", "covers.js"):
                        chunk = browser_files.joinpath(section).read_text("utf-8").encode() + b"\n"
                        assert full_bytes.count(chunk) == 1
                        full_bytes = full_bytes.replace(chunk, b"")
                    gallery = json.dumps(channel_covers()).encode()
                    assert full_bytes.count(gallery) == 1
                    full_bytes = full_bytes.replace(gallery, b"null")
                assert web.extractfile(name).read() == full_bytes


@pytest.mark.parametrize(
    ("payload", "message"),
    [(None, b"Check the Linux server binary"), (bytes(64), b"Expected a Linux amd64 executable")],
)
def test_invalid_server_leaves_no_archive(tmp_path, payload, message):
    server = tmp_path / "server"
    if payload is not None:
        server.write_bytes(payload)
    output = tmp_path / "plugin.tar.gz"
    result = run_plugin(output, "--server", server)
    assert result.returncode == 2
    assert message in result.stderr
    assert not output.exists()
