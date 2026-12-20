"""Offline contracts for explicit local OpenCode routing."""

import asyncio
import json
import os
from pathlib import Path
from unittest.mock import AsyncMock, Mock, call

import pytest

from ghostco import harnesses
from ghostco import opencode as oc

_NATIVE_SERVE = oc._serve
NAME = "glm-4.7-flash:q4_K_M"
LOCAL = "opencode-local/" + NAME
PUBLIC = "opencode/" + NAME
KEY = "GHOSTCO_OPENCODE_OLLAMA"
ORIGIN = "http://127.0.0.1:11434"
SID = "ses_unit123"
INVALID = [
    None,
    "",
    "http://example.org:11434",
    "http://127.0.0.1.example.org:11434",
    "http://user@127.0.0.1:11434",
    ORIGIN + "/other",
    ORIGIN + "?key=value",
    ORIGIN + "#fragment",
    "http://127.0.0.1:0",
    "http://127.0.0.1:65536",
]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv(KEY, raising=False)
    blocked = Mock(side_effect=AssertionError("Unexpected catalog, network or process access"))
    for target in (
        "socket.getaddrinfo",
        "socket.create_connection",
        "asyncio.BaseEventLoop.create_connection",
        "httpx.Client.send",
        "httpx.AsyncClient.send",
        "subprocess.Popen",
        "asyncio.create_subprocess_exec",
        "asyncio.create_subprocess_shell",
        "ghostco.opencode._catalog",
        "ghostco.opencode._invoke",
        "ghostco.opencode._serve",
    ):
        monkeypatch.setattr(target, blocked)
    yield
    blocked.assert_not_called()


@pytest.mark.parametrize("model", [LOCAL, "opencode-local/7B_v2.1:Q4-0", PUBLIC, "opencode/a+b"])
def test_valid_routes(model):
    assert oc.valid_name(model)


@pytest.mark.parametrize(
    "name",
    [
        "",
        "-glm",
        "_glm",
        ".glm",
        "glm:",
        ":tag",
        "glm:a:b",
        "glm:-tag",
        "glm:+tag",
        "glm+4",
        "ｇlm",
        "glm:日本",
        "glm cloud",
        "glm:cloud",
        "glm:7b-cloud",
        "https://example.org/model",
        "../glm",
        "glm/../tag",
        r"glm\..\tag",
        "glm%2Ftag",
    ],
)
def test_invalid_local_name(name):
    assert not oc.valid_name("opencode-local/" + name)


def test_local_profile(tmp_path, monkeypatch):
    monkeypatch.setenv(KEY, ORIGIN)
    env = oc.environment(tmp_path, LOCAL)
    config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    assert config["enabled_providers"] == ["ghostco-local"]
    assert env["OPENCODE_DISABLE_MODELS_FETCH"] == "1"
    assert config["model"] == config["small_model"] == "ghostco-local/" + NAME
    provider = config["provider"]["ghostco-local"]
    assert provider["options"]["baseURL"] == ORIGIN + "/v1"
    assert NAME in provider["models"]
    assert config["permission"] == {"*": "deny"}
    assert config["agent"]["ghostco"]["permission"] == {"*": "deny"}
    assert config["agent"]["ghostco"]["steps"] == 2


def test_public_profile_unchanged(tmp_path, monkeypatch):
    monkeypatch.setenv(KEY, ORIGIN)
    env = oc.environment(tmp_path, PUBLIC)
    config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    assert config["enabled_providers"] == ["opencode"]
    assert config["model"] == config["small_model"] == PUBLIC
    assert config["agent"]["ghostco"]["steps"] == 1
    assert ORIGIN not in str(env)


@pytest.mark.parametrize("endpoint", INVALID)
def test_invalid_local_profile(endpoint, tmp_path, monkeypatch):
    if endpoint is not None:
        monkeypatch.setenv(KEY, endpoint)
    with pytest.raises(ValueError):
        oc.environment(Path(tmp_path), LOCAL)


@pytest.mark.parametrize("endpoint", INVALID)
def test_complete_rejects_before_io(endpoint, monkeypatch):
    if endpoint is not None:
        monkeypatch.setenv(KEY, endpoint)
    with pytest.raises(ValueError):
        asyncio.run(reject_offline(monkeypatch))


@pytest.mark.parametrize(
    ("route", "provider", "other"),
    [(LOCAL, "ghostco-local", "opencode"), (PUBLIC, "opencode", "ghostco-local")],
)
def test_receipt_binds_both_sides(route, provider, other):
    request = {"providerID": provider, "modelID": NAME}
    reply = {
        **request,
        "role": "assistant",
        "parentID": "u",
        "agent": "ghostco",
        "finish": "stop",
        "cost": 0,
        "tokens": {"input": 3, "output": 4},
    }
    receipt = {
        "info": {"id": SID},
        "messages": [
            {"info": {"role": "user", "id": "u", "model": request}},
            {"info": reply, "parts": [{"type": "text", "text": "{}"}]},
        ],
    }
    assert oc.unpack(receipt, SID, route)["model"] == route
    for side in (request, reply):
        for field, wrong in (("providerID", other), ("modelID", "glm-4.7-flash:q8")):
            original = side[field]
            side[field] = wrong
            with pytest.raises(ValueError):
                oc.unpack(receipt, SID, route)
            side[field] = original


async def reject_offline(monkeypatch):
    # Windows creates a loopback socket pair when asyncio starts its event loop.
    blocked = Mock(side_effect=AssertionError("Unexpected socket connection"))
    with monkeypatch.context() as patch:
        patch.setattr("socket.socket.connect", blocked)
        patch.setattr("socket.socket.connect_ex", blocked)
        try:
            await oc.complete(LOCAL, [{"role": "user", "content": "never send"}])
        finally:
            blocked.assert_not_called()


@pytest.mark.parametrize("after", ["12" * 32, "34" * 32, ValueError("missing")])
def test_selected_employee_checks_the_model_twice(tmp_path, monkeypatch, after):
    monkeypatch.setenv(KEY, ORIGIN)
    verify = AsyncMock(side_effect=["12" * 32, after])
    serve = AsyncMock(return_value={"model": LOCAL})
    monkeypatch.setattr(oc.ollama_identity, "fingerprint", verify)
    monkeypatch.setattr(oc, "_serve", serve)
    registry = harnesses.Registry(
        tmp_path,
        None,
        {
            "version": 1,
            "default": "other",
            "instances": {"other": PUBLIC, "lab": LOCAL},
            "roles": {"dev": "lab"},
        },
    )
    assert registry.label("dev") == LOCAL and registry.label("qa") == PUBLIC
    prompt = [{"role": "user", "content": "Unit check"}]
    properties = {"summary": {"type": "string"}, "code": {"type": ["string", "null"]}}
    invocation = registry.client("dev").complete(prompt, properties)
    if after == "12" * 32:
        assert asyncio.run(invocation) == {"model": LOCAL}
    else:
        with pytest.raises(harnesses.ModelError):
            asyncio.run(invocation)
    assert verify.await_args_list == [call(NAME), call(NAME)]
    serve.assert_awaited_once()
    root, env, target, body = serve.await_args.args
    assert "Unit check" in body and target == LOCAL
    assert ORIGIN in env["OPENCODE_CONFIG_CONTENT"] and not root.exists()
    settings = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    options = settings["provider"]["ghostco-local"]["models"][NAME]["options"]
    assert options["temperature"] == 0
    schema = options["response_format"]["json_schema"]["schema"]
    assert schema["properties"] == properties and schema["required"] == list(properties)
    assert not schema["additionalProperties"] and "Unit check" not in str(settings)


def test_missing_tag_stops_before_launch_and_keeps_url_out_of_chat(tmp_path, monkeypatch):
    spec = {"version": 1, "default": "lab", "instances": {"lab": LOCAL}, "roles": {}}
    registry = harnesses.Registry(tmp_path, None, spec)
    assert "Local server not configured" in registry.describe()
    monkeypatch.setenv(KEY, ORIGIN)
    monkeypatch.setattr(oc, "_binary", lambda: Path("opencode"))
    assert ORIGIN not in registry.describe()
    verify = AsyncMock(side_effect=ValueError(ORIGIN))
    monkeypatch.setattr(oc.ollama_identity, "fingerprint", verify)
    with pytest.raises(harnesses.ModelError) as error:
        asyncio.run(registry.client("research").complete([], {}))
    assert ORIGIN not in str(error.value)
    verify.assert_awaited_once_with(NAME)


@pytest.mark.parametrize("installed", [False, True])
def test_local_startup_uses_only_the_existing_ripgrep(tmp_path, monkeypatch, installed):
    """The native client must not bootstrap its search binary from the Internet."""
    root = tmp_path / "isolated"
    bin_dir = tmp_path / "operator-bin"
    root.mkdir()
    bin_dir.mkdir()
    search = bin_dir / ("rg.exe" if os.name == "nt" else "rg")
    search.write_bytes(b"fixture-only")
    search.chmod(0o700)
    monkeypatch.setenv(KEY, ORIGIN)
    monkeypatch.setattr(oc, "_binary", lambda: tmp_path / "opencode")
    monkeypatch.setattr(oc.shutil, "which", lambda name: str(search) if installed else None)

    class Checked(Exception):
        pass

    async def launch(*args, **kwargs):
        assert installed, "started a client that can bootstrap its missing dependency"
        path = kwargs["env"]["PATH"].split(os.pathsep)
        assert str(bin_dir) not in path
        assert Path(path[0]).is_relative_to(root)
        assert (Path(path[0]) / search.name).read_bytes() == b"fixture-only"
        raise Checked

    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    env = oc.environment(root, LOCAL)
    with pytest.raises(Checked if installed else ValueError):
        asyncio.run(_NATIVE_SERVE(root, env, LOCAL, "not sent"))


def test_example_switches_only_dev_and_preserves_existing_conversations(tmp_path, monkeypatch):
    sample = Path(__file__).resolve().parents[1] / "examples/harnesses-opencode-local.json"
    harnesses.install(tmp_path, json.loads(sample.read_text(encoding="utf-8")))
    registry = harnesses.Registry.load(tmp_path)
    pinned = registry.snapshot()
    monkeypatch.setenv(KEY, ORIGIN)
    assert pinned.label("dev") == LOCAL
    for role in ("single", "research", "qa"):
        assert registry.label(role) == "opencode-local/qwen2.5:3b"
    registry.select("dev", "office")
    assert harnesses.Registry.load(tmp_path).label("dev") == "opencode-local/qwen2.5:3b"
    assert pinned.label("dev") == LOCAL
    registry.select("dev", "engineering")
    assert harnesses.Registry.load(tmp_path).label("dev") == LOCAL
