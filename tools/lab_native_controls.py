"""Offline controls probe. Only the lab runner supplies the disposable homes."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch


def _check(value, expected):
    if value != expected:
        raise AssertionError(f"native controls: {value!r} != {expected!r}")


def _presence():
    from harness_computer import presence

    clock = SimpleNamespace(monotonic=lambda: now)
    watch = SimpleNamespace(exact=True, last=lambda: event)
    guard = presence.UserPresence(watch, front=lambda: front)
    with patch.object(presence, "time", clock):
        now, front, event = 10, "one", None
        guard.hand_back()
        _check(guard.check(), None)
        now, event = 11, (11, "keyboard")
        blocked = guard.check()
        _check(blocked["check"], "user_input")
        now += blocked["wait_seconds"] - 0.01
        _check(guard.check()["check"], "user_input")
        now = 11 + blocked["wait_seconds"]
        _check(guard.check(), None)
        now, front, event = 20, "two", (20, "mouse")
        takeover = guard.check()
        _check(takeover["took_over"], True)
        guard.hand_back()
        _check(guard.check(), None)
    return {"quiet_seconds": blocked["wait_seconds"], "takeover": takeover["took_over"]}


def _access(root):
    from harness.sdk import access, connectors
    from harness_agent import host
    from harness_agent.memory.learning import Learning
    from harness_agent.memory.state import Identity
    from harness_agent.places import places

    names = ["one", "two", "retired"]

    def identity(name, **kwargs):
        # Skip creation and migration, which may run Git. Keep real file-backed policies.
        bot = object.__new__(Identity)
        bot.id, bot.directory, bot.config = name, root / name, {}
        bot.directory.mkdir(exist_ok=True)
        return bot

    bot = identity("one")
    places.add(bot, "folder", folder=str(root))
    places.add(bot, "browser")
    places.add(bot, "desktop")
    kinds = [row["kind"] for row in places.load(identity("one"))]
    _check(kinds, ["folder", "browser", "desktop"])
    (identity("retired").directory / host.state.RETIRED).touch()
    server = SimpleNamespace(app=SimpleNamespace(directory=root))
    with (
        patch.object(host, "Identity", identity),
        patch.object(host.state, "agents_root", return_value=root),
        patch.object(host.state, "identities", return_value=names),
        patch.object(host.state, "current", return_value="one"),
        patch.object(host, "_all_global_skills", return_value=([], [])),
        patch.object(host, "_capabilities_status", return_value={}),
        patch.object(connectors, "mcp_servers", return_value=[{"name": "sample"}]),
        patch.object(Learning, "skills", return_value=[]),
        patch.object(Identity, "avatar_info", return_value={}),
    ):
        host.access(server, {"action": "set_mode", "identity": "one", "mode": "selected"})
        host.access(
            server,
            {
                "action": "set_capability",
                "identity": "one",
                "capability": "desktop",
                "allowed": False,
            },
        )
        selections = []
        for selected in (["two"], ["one"], []):
            reply = host.access(
                server,
                {"action": "set_item_bots", "domain": "mcp", "name": "sample", "bots": selected},
            )
            _check(reply["result"]["updated"], names[:2])
            policies = [identity(name).access_policy() for name in names]
            allowed = [
                name
                for name, policy in zip(names, policies, strict=True)
                if access.allows_item(policy, "mcp", "sample")
            ]
            _check(allowed, selected + ["retired"])
            selections.append(allowed[:-1])
        _check([access.allows_item(p, "mcp", "new") for p in policies[:2]], [False, True])
        desktop = [access.allows_environment_kind(p, "desktop") for p in policies[:2]]
        _check(desktop, [False, True])
        _check(access.allows_environment_kind(policies[0], "browser"), True)
    return {"registered": kinds, "active_tool_users": selections, "desktop": desktop}


def _decisions(root):
    from harness.sdk import Settings
    from harness_agent.safety.approvals import Approvals, parse

    messages = []
    polls = iter((None, "fixture poll limit"))
    life = SimpleNamespace(
        identity=SimpleNamespace(directory=root, id="one", name="One"),
        clock=lambda: now,
        current={},
        closing=Event(),
        stopping=lambda chat: next(polls),
        chats=SimpleNamespace(record=lambda *args, **kwargs: None),
        places={
            "lab": SimpleNamespace(
                id="lab",
                online=True,
                row={"owner": "owner"},
                act=lambda verb, payload, target: (
                    messages.append(payload["text"]) or {"end": "done"}
                ),
            )
        },
        channel_kinds={"lab": {"messages": {"send": "send"}}},
    )
    queue = Approvals(life)
    replies = []

    def on_request(_, event):
        nonlocal now
        key = event["data"]["id"]
        if len(messages) == 1:
            replies.append(queue.answer(key, False))
            replies.append(queue.answer(*parse(messages[-1].split()[0] + " approve")))
        else:
            _check(len(messages), 2)
            now = queue.pending()[0]["expires"]
            _check(now, 160)

    life.tell = on_request
    now = 100
    settings = {"approvals": {"timeout_minutes": 1}, "general": {"notifications": True}}
    with patch.object(Settings, "get", return_value=settings):
        _check(queue.ask("room", "Fixture", effect="send")[0], "rejected")
        _check([r["handled_elsewhere"] for r in replies], [False, True])
        _check(replies[1]["state"], "rejected")
        _check(
            queue.ask("room", "Fixture", effect="send"), ("cancelled", "nobody answered in time")
        )
        late = queue.answer(*parse(messages[-1].split()[0] + " approve"))
        _check((late["state"], late["handled_elsewhere"]), ("cancelled", True))
        _check(now, 160)
        cursor = queue.notifications()[-1]["id"]
        for kind in ("limit", "failed", "login"):
            queue.notify(kind, "Fixture", "Body", chat="room")
        settings["general"]["notifications"] = False
        for kind in ("approval", "limit", "failed", "login"):
            _check(queue.notify(kind, "Muted", "Body"), None)
    saved = Approvals(life)
    kinds = [row["kind"] for row in saved.notifications(after=cursor)]
    _check(kinds, ["limit", "failed", "login"])
    _check([row["kind"] for row in saved.notifications()], ["approval", "approval", *kinds])
    states = [row["state"] for row in saved.rows]
    _check(states, ["rejected", "cancelled"])
    return {"states": states, "timeout_seconds": now - 100, "after_cursor": kinds}


def exercise() -> dict:
    for key in ("HARNESS_HOME", "HARNESS_DATA"):
        if not os.environ.get(key) or not Path(os.environ[key]).resolve().is_relative_to(
            Path.cwd()
        ):
            raise ValueError("disposable home required")
    with TemporaryDirectory(dir=os.environ["HARNESS_HOME"]) as tmp:
        root = Path(tmp)
        return {**_presence(), **_access(root), **_decisions(root)}
