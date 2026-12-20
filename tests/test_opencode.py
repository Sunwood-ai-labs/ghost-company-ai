"""The external agent may only return a single answer for the requested model."""

import asyncio
import json
from pathlib import Path

import pytest

from ghostco import opencode as oc


def transcript(model="demo-free", *, cost=0, text='{"summary":"ok"}'):
    return {
        "info": {"id": "ses_unit123"},
        "messages": [
            {
                "info": {
                    "id": "u",
                    "role": "user",
                    "model": {"providerID": "opencode", "modelID": model},
                }
            },
            {
                "info": {
                    "id": "a",
                    "parentID": "u",
                    "role": "assistant",
                    "providerID": "opencode",
                    "modelID": model,
                    "agent": "ghostco",
                    "cost": cost,
                    "finish": "stop",
                    "tokens": {"input": 3, "output": 4},
                },
                "parts": [
                    {"type": "step-start"},
                    {"type": "text", "text": text},
                    {"type": "step-finish", "reason": "stop", "cost": cost},
                ],
            },
        ],
    }


def parse(raw):
    return oc.unpack(raw, "ses_unit123", "opencode/demo-free")


def test_text_only_answer():
    p = parse(transcript())
    assert p["usage"] == {"prompt_tokens": 3, "completion_tokens": 4}
    assert p["model"] == "opencode/demo-free"
    assert json.loads(p["choices"][0]["message"]["content"]) == {"summary": "ok"}


@pytest.mark.parametrize(
    "change",
    [
        "model",
        "provider",
        "agent",
        "parentID",
        "finish",
        "cost",
        "tool",
        "unknown",
        "error",
        "session",
        "duplicate",
        "blank",
        "non-object",
    ],
)
def test_rejected_results(change):
    d = transcript()
    item = d["messages"][-1]
    if change in {"provider", "model"}:
        item["info"][change + "ID"] = "other"
    elif change in {"tool", "unknown"}:
        item["parts"].append({"type": change})
    elif change == "session":
        d["info"]["id"] = "ses_different"
    elif change == "duplicate":
        d["messages"].append(item)
    elif change == "blank":
        item["parts"][1]["text"] = "  "
    elif change == "non-object":
        d = None
    else:
        item["info"][change] = 1 if change == "cost" else "no"
    with pytest.raises(ValueError):
        parse(d)


def test_private_runtime(tmp_path, monkeypatch):
    for name in (
        "MM_BOT_TOKEN",
        "ZAI_API_KEY",
        "OPENAI_API_KEY",
        "OPENCODE_CONFIG",
        "GIT_ASKPASS",
        "SSH_AUTH_SOCK",
        "HTTP_PROXY",
        "NODE_OPTIONS",
        "BUN_OPTIONS",
        "PYTHONPATH",
        "ANTHROPIC_AUTH_TOKEN",
    ):
        monkeypatch.setenv(name, "DO_NOT_INHERIT")
    env = oc.environment(tmp_path, "opencode/demo-free")
    assert "DO_NOT_INHERIT" not in str(env)
    assert Path(env["HOME"]).resolve().is_relative_to(tmp_path)
    settings = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    assert settings["share"] == "disabled"
    assert settings["permission"] == {"*": "deny"}
    assert settings["agent"]["ghostco"]["permission"] == {"*": "deny"}
    assert settings["small_model"] == "opencode/demo-free"


def test_reject_paid_before_prompt(monkeypatch):
    calls = []

    async def offline(*args, **kwargs):
        calls.append((args, kwargs))
        return 'opencode/demo-free\n{"id":"demo-free","providerID":"opencode","cost":{"input":0,"output":0},"status":"active"}'

    monkeypatch.setattr(oc, "_invoke", offline)
    with pytest.raises(ValueError):
        asyncio.run(
            oc.complete("opencode/unsupported", [{"role": "user", "content": "MUST_NOT_SEND"}])
        )
    assert len(calls) == 1 and "MUST_NOT_SEND" not in str(calls)


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("limited", "Free usage limit reached"),
        ("limited", "status 429 too many requests"),
        ("authentication", "Unauthorized"),
        ("network", "TLS certificate error"),
        ("unavailable", "service unavailable (503)"),
        ("unavailable", "unexpected token k9-PRIVATE"),
    ],
)
def test_retry_is_terminal_without_exposing_provider_details(code, message):
    with pytest.raises(oc.ProviderStopped) as info:
        oc._event(
            {
                "type": "session.status",
                "properties": {
                    "sessionID": "ses_demo123",
                    "status": {"type": "retry", "message": message},
                },
            },
            "ses_demo123",
        )
    assert info.value.code == code and "PRIVATE" not in str(info.value)


def test_session_events_are_bound_to_an_exact_id():
    sid = "ses_own123"
    payload = {
        "type": "session.status",
        "properties": {"sessionID": "ses_elsewhere", "status": {"type": "idle"}},
    }
    assert not oc._event(payload, sid)
    payload["properties"]["sessionID"] = sid
    assert oc._event(payload, sid)
    for kind in ("permission.asked", "question.asked", "session.error"):
        with pytest.raises(oc.ProviderStopped):
            oc._event({"type": kind, "properties": {"sessionID": sid}}, sid)


@pytest.mark.parametrize("field", ["input", "output"])
@pytest.mark.parametrize("invalid", [True, -1, "1"])
def test_bad_authoritative_usage_is_rejected(field, invalid):
    data = transcript()
    data["messages"][1]["info"]["tokens"][field] = invalid
    with pytest.raises(ValueError):
        parse(data)
