"""Offline checks for a caller-isolated The Harness checkout."""

import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace


def _check(condition, message):
    if not condition:
        raise RuntimeError(message)


def _memory(root):
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.session import Session

    owner = Identity("owner", root=root)
    with closing(Session(owner, None, session="main")) as session:
        session.remember("private-note", "amberquartz", scope="private", visibility="private")
        session.remember("chat-note", "cobaltfern", scope="chat", visibility="shared")

    owner = Identity("owner", root=root, create=False)
    other = Identity("visitor", root=root)
    with closing(Session(owner, None, session="main")) as session:
        hits = session.recall("amberquartz")["matches"]
        _check([h["key"] for h in hits] == ["private-note"], "owner recall")
        _check(not other.recall("amberquartz", chat="main"), "identity leak")
        _check(not owner.recall("amberquartz", chat="main", private=False), "private leak")
        visible = owner.recall("cobaltfern", chat="main", private=False)
        _check([h["key"] for h in visible] == ["chat-note"], "same-room lookup")
        local = owner.memory(chat="main")["entries"]
        _check(local["chat-note"]["text"] == "cobaltfern", "chat reload")
        _check("chat-note" not in owner.memory(chat="second")["entries"], "chat view leak")
        _check(not owner.recall("cobaltfern", chat="second", private=False), "room leak")
        cross = owner.recall("cobaltfern", chat="second", private=True)
        for key, scope in (("private-note", "private"), ("chat-note", "chat")):
            _check(session.forget(key, scope=scope)["deleted"], "forget failed")

    fresh = Identity("owner", root=root, create=False)
    for term in ("amberquartz", "cobaltfern"):
        _check(not fresh.recall(term, chat="main"), "forgotten item searchable")
    _check(not {"private-note", "chat-note"} & fresh.memory()["entries"].keys(), "stale entry")
    return fresh, {
        "owner_hits": len(hits),
        "other_identity_hits": 0,
        "shared_private_hits": 0,
        "same_room_hits": len(visible),
        "other_room_hits": 0,
        "owner_cross_chat_search_hits": len(cross),
        "forgotten": 2,
    }


def _calendar(owner):
    from harness_agent.places.calendar import Calendar
    from harness_agent.places.chats import Chats

    now = 1800000000
    at = now + 120
    with closing(Chats(owner)) as chats:
        # Calendar only needs these three dependencies. No Life loop or model.
        context = SimpleNamespace(identity=owner, chats=chats, clock=lambda: now)
        cal = Calendar(context)
        key = cal.add("sample", now + 60, repeat="daily")["id"]
        cal.update(key, title="changed", at=at)
        cal.remove(key)
        cal = Calendar(context)
        _check(not cal.entries and not cal.peek_due(at), "cancel failed")
        row = cal.restore(key)
        _check(
            (row["id"], row["title"], row["at"], row["repeat"]) == (key, "changed", at, "daily"),
            "restore failed",
        )
        _check(not cal.peek_due(at - 1), "early occurrence")
        now = at
        due = cal.due(now)
        _check([(r["id"], r["due_at"]) for r in due] == [(key, at)], "due mismatch")
        cal.log(event="due", entry_id=key, due_at=due[0]["due_at"])
        cal = Calendar(context)
        _check(not cal.due(now), "duplicate after reload")
        upcoming = cal.peek_due(at + 86400)
        _check(
            len(upcoming) == 1 and upcoming[0]["id"] == key and upcoming[0]["due_at"] > at,
            "repeat missing",
        )
        history = cal.happened(at, at)
        _check(
            history == [{"time": at, "event": "due", "entry_id": key, "due_at": at}],
            "calendar log mismatch",
        )
        cal.remove(key)

    with closing(Chats(owner)) as chats:
        actions = [
            r["action"]
            for r in chats.read("main")
            if r["event"] == "calendar" and r["entry"]["id"] == key
        ]
        _check(
            actions == ["added", "changed", "removed", "restored", "removed"],
            "calendar actions mismatch",
        )
    return {
        "due": len(due),
        "duplicates": 0,
        "repeat_pending": len(upcoming),
        "explicit_log_rows": len(history),
        "actions": actions,
    }


def exercise() -> dict:
    """Call only after configuring the isolated home and importing harness."""
    for name in ("HARNESS_HOME", "HARNESS_DATA", "HOME", "USERPROFILE"):
        _check(os.environ.get(name) and Path(os.environ[name]).is_absolute(), "missing lab home")
    data = Path(os.environ["HARNESS_DATA"])
    data.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=data) as root:
        owner, memory = _memory(root)
        return {"memory": memory, "calendar": _calendar(owner)}
