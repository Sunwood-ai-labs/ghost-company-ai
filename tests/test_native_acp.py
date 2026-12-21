"""The fixed operator probe makes no persistent account or project changes."""

import json
from types import SimpleNamespace

import pytest

from ghostco import native_acp as acp

MODEL = "maple:4b"
ROUTE = "ghostco-local/" + MODEL
VALUE = "MAPLE-897301"


def test_ephemeral_local_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("GHOSTCO_OPENCODE_OLLAMA", "http://127.0.0.1:10012")
    monkeypatch.setenv("OPENAI_API_KEY", "secret-for-test")
    monkeypatch.setenv("OPENCODE_CONFIG", "private-config")
    env = acp.settings(tmp_path, MODEL, "http://127.0.0.1:10223")
    assert not {"OPENAI_API_KEY", "OPENCODE_CONFIG"}.intersection(env)
    config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    assert config["default_agent"] == "ghostco"
    assert config["model"] == config["small_model"] == ROUTE
    assert config["permission"] == {"*": "deny"}
    assert config["enabled_providers"] == ["ghostco-local"]
    assert config["plugin"] == [] and config["mcp"] == {}
    assert config["agent"]["title"]["disable"] and env["OPENCODE_DISABLE_MODELS_FETCH"] == "1"
    provider = config["provider"]["ghostco-local"]
    assert list(provider["models"]) == [MODEL]
    assert provider["options"]["baseURL"] == "http://127.0.0.1:10223/v1"


@pytest.mark.parametrize(
    "model,origin",
    [
        ("cloud:4b", "http://127.0.0.1:10223"),
        ("x", "http://127.0.0.1:10223"),
        (MODEL, "http://10.1.1.1:10223"),
        (MODEL, "http://host:3811"),
        (MODEL, "http://127.0.0.1:1234/path"),
    ],
)
def test_reject_before_creation(tmp_path, model, origin):
    with pytest.raises(ValueError):
        acp.settings(tmp_path / "not-created", model, origin)
    assert not list(tmp_path.iterdir())


def peer(model=ROUTE, mode="ghostco"):
    return SimpleNamespace(
        ready=True,
        external_id="sample",
        active=None,
        options=[
            {"category": "model", "currentValue": model},
            {"category": "mode", "currentValue": mode},
        ],
    )


def test_one_selected_local_model():
    acp.selected(peer(), MODEL)
    obj = peer()
    obj.options.append(obj.options[0])
    for other in (peer("hosted/service"), peer(mode="build"), obj):
        with pytest.raises(ValueError):
            acp.selected(other, MODEL)


def test_check_end_of_turn():
    rows = [
        {"event": "agent_message", "text": json.dumps({"answer": VALUE})},
        {"event": "external_turn_end", "stop_reason": "end_turn"},
    ]
    acp.receipt(rows, VALUE)
    for bad in (
        [],
        rows[:1],
        rows * 2,
        rows[::-1],
        [dict(rows[0], text="not JSON"), rows[1]],
        [dict(rows[0], text='{"answer":"other"}'), rows[1]],
        [dict(rows[0], text='{"answer":"MAPLE-897301","task":1}'), rows[1]],
        [rows[0], dict(rows[1], stop_reason="cancelled")],
        [*rows, {"event": "action_refused"}],
        [{"event": "span_start"}, *rows],
    ):
        with pytest.raises(ValueError):
            acp.receipt(bad, VALUE)


@pytest.mark.parametrize("unavailable", ["model", "executable", "timeout"])
def test_check_guidance(monkeypatch, tmp_path, capsys, unavailable):
    from ghostco import native, ollama_identity, opencode

    monkeypatch.setattr(native, "home_dir", lambda **kwargs: tmp_path)
    monkeypatch.setattr(native, "checked", lambda path: path)

    async def fingerprint(*a, **k):
        if unavailable == "model":
            raise ValueError("private-local-address")
        return "a" * 64

    def executable():
        if unavailable == "executable":
            raise ValueError("private-local-path")
        return tmp_path / "example"

    def timeout(*a, **k):
        raise acp.subprocess.TimeoutExpired("private-command", 149)

    monkeypatch.setattr(ollama_identity, "fingerprint", fingerprint)
    monkeypatch.setattr(opencode, "_binary", executable)
    monkeypatch.setattr(acp.subprocess, "Popen", timeout)
    assert native.main(["acp-check", MODEL]) == 1
    out, err = capsys.readouterr()
    assert not out and "private" not in err
    expected = {"model": "Ollama", "executable": "GHOSTCO_OPENCODE_BIN", "timeout": "時間"}
    assert expected[unavailable] in err
