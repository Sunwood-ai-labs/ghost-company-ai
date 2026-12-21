"""Run only in the caller's disposable Harness home, after importing harness."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Event
from unittest.mock import patch

from harness import access, model_list, paths
from harness_agent.memory.state import Identity
from harness_external_agents.acp import AcpSession

_PEER = r"""
import json, os, sys, threading
timer = threading.Timer(12, os._exit, args=(91,))
timer.daemon = True
timer.start()

def send(**fields):
    print(json.dumps(dict(jsonrpc="2.0", **fields)), flush=True)

def read(method):
    frame = json.loads(sys.stdin.readline())
    assert frame["jsonrpc"] == "2.0" and frame.get("method") == method
    return frame

def options(value):
    return [{"category":"model", "id":"choice", "type":"select", "currentValue":value,
             "options":[{"value":m,"name":m} for m in ("alpha","beta")]}]

init = read("initialize")
assert init["params"]["protocolVersion"] == 1
send(id=init["id"], result=dict(protocolVersion=1, agentCapabilities={},
                               authMethods=[dict(id="fixture",name="Fixture")]))
auth = read("authenticate")
assert auth["params"]["methodId"] == "fixture"
send(id=auth["id"], result={})
new = read("session/new")
assert not new["params"]["mcpServers"]
send(id=new["id"], result=dict(sessionId="isolated",configOptions=options("alpha")))
change = read("session/set_config_option")
assert change["params"] == dict(sessionId="isolated",configId="choice",value="beta")
send(id=change["id"], result=dict(configOptions=options("beta")))
prompt = read("session/prompt")
assert prompt["params"] == dict(sessionId="isolated",prompt=[dict(type="text",text="probe")])
send(id=81, method="session/request_permission", params=dict(sessionId="isolated",
     toolCall=dict(toolCallId="call1",title="blocked"),
     options=[dict(kind="allow_once",optionId="yes"),dict(kind="reject_once",optionId="no")]))
reply = read(None)
assert reply["id"] == 81 and reply["result"]["outcome"] == dict(outcome="selected",optionId="no")
send(method="session/update",params=dict(sessionId="isolated",update=dict(
     sessionUpdate="agent_message_chunk",content=dict(type="text",text="denied-ok"))))
send(id=prompt["id"], result=dict(stopReason="end_turn"))
assert sys.stdin.readline() == ""
timer.cancel()
"""


def _require(condition, label):
    if not condition:
        raise AssertionError(label)


def _settings(root):
    # Exercise file-backed methods without starting identity creation/migration or Git.
    def identity(name):
        obj = object.__new__(Identity)
        obj.directory = root / name
        obj.directory.mkdir(exist_ok=True)
        obj.config = {}
        return obj

    catalog = root / "models.json"
    catalog.write_text("[]", encoding="utf-8")
    for name in ("alpha", "beta"):
        model_list.models(root, {"action": "save", "provider": "acp:fixture", "model": name})
    before = catalog.read_bytes()
    with (
        patch("subprocess.Popen", side_effect=AssertionError("unexpected launch")) as launch,
        patch(
            "harness.onboarding.prepare_agent",
            side_effect=AssertionError("unexpected preparation"),
        ) as prepare,
    ):
        rows = model_list.models(root)
        _require([row["model"] for row in rows] == ["alpha", "beta"], "catalog")
        _require(catalog.read_bytes() == before, "catalog mutated")
        prepare.assert_not_called()
        launch.assert_not_called()
    first, second = [row["id"] for row in rows]
    (root / "config.toml").write_text(f'[agent]\nmodel = "{first}"\n', encoding="utf-8")
    bot = identity("one")
    _require(bot.model_entry() == first, "global")
    bot.set_setting("model", second)
    _require(
        model_list.select(root, identity("one").model_entry())["model"] == "beta",
        "override",
    )
    _require(identity("two").model_entry() == first, "independent")
    bot.set_setting("model", None)
    _require(identity("one").model_entry() == first, "restore")

    policy = access.set_item_access(None, "mcp", "blocked", False)
    bot.set_access_policy(policy)
    for mode, new_allowed in (("all", True), ("selected", False), ("all", True)):
        policy = access.set_mode(policy, mode, known_mcp=["blocked", "ok"])
        bot.set_access_policy(policy)
        policy = identity("one").access_policy()
        _require(policy["mode"] == mode, "mode")
        _require(
            [access.allows_item(policy, "mcp", n) for n in ("blocked", "ok", "new")]
            == [False, True, new_allowed],
            "access",
        )
    _require(
        access.allows_item(identity("two").access_policy(), "mcp", "blocked"),
        "other bot",
    )
    return policy


def _conversation(root, policy):
    env = {
        key: os.environ[key]
        for key in ("SYSTEMROOT", "HOME", "USERPROFILE", "HARNESS_HOME", "HARNESS_DATA")
        if key in os.environ
    }
    argv = [sys.executable, "-I", "-S", "-B", "-u", "-c", _PEER]
    client = AcpSession(root / "run", "acp:fixture", root, argv, environment=env)
    client.auth_method = "fixture"
    finished = Event()
    original = client.state

    def observe(status, reason, **detail):
        original(status, reason, **detail)
        if status == "IDLE" and client.turn:
            finished.set()

    def guard(name, args):
        if not access.allows_item(policy, "mcp", name):
            return {"end": "refused", "reason": "fixture policy"}

    client.state = observe
    client.action_guard = guard
    try:
        client.open("", ())
        _require(client.external_id == "isolated" and client.ready, "open")
        _require(client.options[0]["currentValue"] == "alpha", "initial")
        client.set_model("beta")
        _require(client.options[0]["currentValue"] == "beta", "switch")
        client.send_message("probe")
        _require(finished.wait(5), "turn deadline")
        with client.lock:
            _require(client.reply_chunks == ["denied-ok"] and client.active is None, "reply")
        events = [
            json.loads(line)
            for line in (client.directory / "events.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        _require(
            any(e.get("event") == "action_refused" and e.get("tool") == "blocked" for e in events),
            "refusal",
        )
        _require(
            any(e.get("event") == "agent_message" and e.get("text") == "denied-ok" for e in events),
            "message",
        )
    finally:
        if client.peer:
            process = client.peer.process
            with client.lock:
                try:
                    process.stdin.close()
                    process.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired):
                    process.kill()
                    process.wait(timeout=2)
                finally:
                    client.close()
            _require(process.returncode == 0, "peer exit")


def exercise() -> dict:
    for key in ("HOME", "USERPROFILE", "HARNESS_HOME", "HARNESS_DATA"):
        _require(os.environ.get(key), key)
    data = paths.data()
    data.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory(dir=data, prefix="acp-") as temp,
        patch.dict(os.environ, HARNESS_DATA=temp),
    ):
        root = Path(temp)
        policy = _settings(root)
        _conversation(root, policy)
    return {
        "saved_models": 2,
        "catalog_launches": 0,
        "access_modes": 2,
        "acp_fixture_sessions": 1,
        "fixture_auth": 1,
        "model_switches": 1,
        "turns": 1,
        "rejections": 1,
        "peer_exit": 0,
    }
