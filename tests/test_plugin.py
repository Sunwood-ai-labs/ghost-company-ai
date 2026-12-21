"""The Web App plugin is a reproducible web bundle with no server executable."""

import base64
import hashlib
import io
import json
import tarfile
from importlib.resources import files

import pytest

from ghostco.plugin import ID, bundle, export


def test_manifest_and_site_scoped_script():
    data = bundle()
    assert data == bundle()
    with tarfile.open(mode="r:gz", fileobj=io.BytesIO(data)) as tar:
        frame = tar.extractfile(tar.getnames()[-1]).read()
        filename = "diagram-" + hashlib.sha256(frame).hexdigest()[:24] + ".html"
        assert tar.getnames() == [
            ID + "/plugin.json",
            ID + "/webapp/dist/main.js",
            ID + "/webapp/dist/" + filename,
        ]
        assert b"Content-Security-Policy" in frame and b"connect-src 'none'" in frame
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
        assert filename in script and "srcDoc" not in script
        assert "registerMessageWillFormatHook(" in script
        assert "formatGhostCommand(post, message, store)" in script
        assert "ghostSidebar(store)" in script
        assert "gc-channel-icon" in script
        assert "gc-chat-command" in script
        assert "registerPostEditorActionComponent" in script
        assert "searchFormContainer" in script
        assert "sbrSearchFormContainer" in script
        assert (
            "data:image/svg+xml;base64,"
            + base64.b64encode(
                files("ghostco.browser").joinpath("ghost-company.svg").read_bytes()
            ).decode("ascii")
            in script
        )
        # Only the pinned Client4 SDK may handle CSRF for the preference API.
        sdk = files("ghostco.browser").joinpath("vendor/ghost-client.js").read_bytes()
        assert hashlib.sha256(sdk).hexdigest() == (
            "e103a8b98c927c2638ca1a99eaf730ee53d1852dcf1fc93840b43b020908a9ac"
        )
        assert script.count(sdk.decode()) == 1
        script = script.replace(sdk.decode(), "")
        assert script.count("ghostPreferencesClient(") == 3
        assert script.count("ghostPreferencesClient(site).getOptions({method, headers})") == 2
        assert script.count('"/plugins/ai.sunwood.ghost-company/departments/"') == 1
        assert '"X-Ghost-Departments":"1"' in script
        assert 'route("departments"' in script and "openDepartments({...options" in script
        assert '"X-Ghost-Drive":"1"' in script
        assert "openDrive(options,selection)" in script
        assert script.count("/plugins/ai.sunwood.ghost-company/drive/") == 1
        assert 'base + (row ? "/" + row.id : "")' in script
        assert script.count("client.savePreferences(") == 1
        assert script.count("client.getUserPreferences(") == 1
        for forbidden in (
            "document.cookie",
            "XMLHttpRequest",
            "WebSocket",
            "innerHTML",
        ):
            assert forbidden not in script
        assert "https://github.com/Sunwood-ai-labs/ghost-company-ai/" in script
        # The two existing loopback API checks stay scoped to the Mattermost origin.
        local = '["127.0.0.1","[::1]","localhost"].includes(site.hostname)'
        local_drive = '["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)'
        assert script.count(local) == 1 and script.count(local_drive) == 2
        # A local Gitea URL is a user-followed anchor, never a Web App API endpoint.
        local_link = 'if (scheme === "http") return host === "127.0.0.1" && !!port;'
        renderer = files("ghostco.browser").joinpath("replies.js").read_text(encoding="utf8")
        assert script.count(local_link) == renderer.count(local_link) == 1
        assert "127.0.0.1" not in script.replace(local, "").replace(local_drive, "").replace(
            local_link, ""
        )
        assert not any(
            key in renderer for key in ("fetch(", "window.open(", "location.", "sendBeacon(")
        )
        assert 'target:"_blank", rel:"noopener noreferrer"' in renderer
        assert "registerPostMessageAttachmentComponent" in script
        # A single non-identifying palette preference. No post, token or user data.
        storage = [line.strip() for line in script.splitlines() if "localStorage" in line]
        assert storage == [
            "const language = window.localStorage.getItem(languageKey);",
            "window.localStorage.setItem(languageKey, language);",
            "const saved = window.localStorage.getItem(paletteKey);",
            "window.localStorage.setItem(paletteKey, choice);",
        ]
        assert "const paletteKey = pluginId +" in script
        assert '["violet", tr("すみれ", "Violet")' in script
        assert '["native", tr("Mattermost標準", "Mattermost")' in script
        assert script.count("fetch(") == 3
        assert script.count("/api/v4/") == 1
        for key, value in (
            ("credentials", "same-origin"),
            ("mode", "same-origin"),
            ("redirect", "error"),
        ):
            assert script.replace(": ", ":").count(f'{key}:"{value}"') >= 3
        assert "/api/v4/channels/" in script
        for setting in (
            'mode: "same-origin"',
            'credentials: "same-origin"',
            'redirect: "error"',
            'method: "GET"',
        ):
            assert setting in script


def test_plugin_export_preserves_user_output(tmp_path):
    path = tmp_path / "ghost.tar.gz"
    export(path)
    assert path.read_bytes() == bundle()
    with pytest.raises(FileExistsError):
        export(path)
