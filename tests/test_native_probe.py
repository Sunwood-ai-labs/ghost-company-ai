"""Probe an existing local selection through the upstream client with a loopback fixture."""

import json
import os
import shutil
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest

from ghostco import native

pytestmark = pytest.mark.skipif(not os.getenv("GHOSTCO_NATIVE_LAB_HOME"), reason="needs pinned SDK")


@contextmanager
def endpoint():
    calls = []
    mode = ["ok"]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, obj, code=200):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            calls.append(self.path)
            changed = mode[0] == "swapped" and len(calls) > 1
            self.send_json(
                {
                    "models": [
                        {
                            "name": "desk:4b",
                            "size": 2048,
                            "digest": ("ef" if changed else "ab") * 32,
                        }
                    ]
                }
            )

        def do_POST(self):
            msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, self.headers.get("Authorization"), msg))
            if mode[0] == "redirect":
                self.send_response(307)
                self.send_header("Location", "/private")
                self.end_headers()
                return
            self.send_json(
                {
                    "id": "chatcmpl-mock",
                    "model": "wrong:4b" if mode[0] == "alias" else "desk:4b",
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": "MAPLE" if mode[0] != "bad" else "PRIVATE_DATA",
                            },
                        }
                    ],
                    "usage": {"prompt_tokens": 21, "completion_tokens": 3, "total_tokens": 24},
                }
            )

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.03}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", calls, mode
        finally:
            server.shutdown()
            worker.join(3)
            assert not worker.is_alive()


def test_probe_registered_only(tmp_path, monkeypatch, capfd):
    home = tmp_path / "company"
    home.mkdir(mode=0o700)
    (home / "native").mkdir(mode=0o700)
    runtime = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    shutil.copytree(runtime, home / "native/runtime")
    monkeypatch.setenv("GHOSTCO_HOME", str(home))
    monkeypatch.delenv("NEKOSHIFT_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "PRIVATE_DATA")
    model_file = home / "native/operator/harness/models.json"
    with endpoint() as (base, calls, mode):
        args = ["desk:4b", "--origin", base]
        assert native.main(["probe", *args]) == 1
        assert calls == ["/api/tags"] and not model_file.exists()
        assert native.main(["local", *args]) == 0
        saved = model_file.read_bytes()
        calls.clear()
        capfd.readouterr()
        assert native.main(["probe", *args]) == 0
        assert len(calls) == 3
        assert calls[0] == calls[-1] == "/api/tags"
        path, auth, payload = calls[1]
        assert path == "/v1/chat/completions" and auth is None
        assert payload["model"] == "desk:4b"
        assert not payload.get("tools") and not payload.get("stream")
        assert len(payload["messages"]) == 2
        assert payload["messages"][-1]["role"] == "user"
        assert "MAPLE" in payload["messages"][-1]["content"]
        assert "接続を確認" in capfd.readouterr().out
        for failure in ("alias", "redirect", "bad", "swapped"):
            mode[0] = failure
            calls.clear()
            assert native.main(["probe", *args]) == 1
            assert sum(isinstance(call, tuple) for call in calls) == 1
            out, err = capfd.readouterr()
            assert "PRIVATE_DATA" not in out + err
            assert "接続を確認しました" not in out + err
        assert model_file.read_bytes() == saved
        assert not (model_file.parent / "host/host.json").exists()
        data = json.loads(saved)
        for edit in ({"enabled": False}, {"base_url": base + "/private"}):
            calls.clear()
            model_file.write_text(json.dumps([{**data[0], **edit}]), encoding="utf-8")
            assert native.main(["probe", *args]) == 1
            assert calls == ["/api/tags"]
