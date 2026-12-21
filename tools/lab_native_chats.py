"""Offline SDK chat routes and recovery in a disposable Harness home."""

import json
import os
from contextlib import ExitStack
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit


def check(ok, label):
    if not ok:
        raise AssertionError(label)


class LocalTransport:
    """Dispatch the SDK client's requests directly to upstream route functions."""

    def __init__(self, life):
        self.life = life

    def post(self, path, body, timeout=None):
        from harness_agent import host

        routes = {"/api/agent/new_chat": host.new_chat, "/api/agent/chats": host.chats}
        with patch.object(host, "_life", return_value=self.life):
            return routes[path](None, body)

    def get(self, url):
        parts = urlsplit(url)
        return self.post(parts.path, dict(parse_qsl(parts.query)))


def lifecycle(ghost, life):
    from harness.sdk import data, model_list

    chat = ghost.new_chat("draft")

    def row(archived=False):
        return next(r for r in ghost.chats(archived=archived) if r["chat"] == chat)

    check(row()["title"] == "draft", "creation")
    with patch.dict(life.places, {"lab": SimpleNamespace(kind="folder", row={"id": "lab"})}):
        ghost.chat_place(chat, place="lab")
        check(row()["place"] == "lab", "workspace binding")
        ghost.chat_place(chat)
        check(not row().get("place"), "workspace release")
    ghost.rename_chat(chat, "review")
    check(row()["title"] == "review", "rename")
    for on in (True, False):
        ghost.pin_chat(chat, on)
        check(row()["pinned"] is on, "pin")
    ghost.archive_chat(chat)
    check(all(r["chat"] != chat for r in ghost.chats()) and row(True)["archived"], "archive")
    ghost.archive_chat(chat, False)
    check(not row()["archived"], "restore")
    entries = model_list.models(
        data(), {"action": "save", "provider": "openai", "model": "lab-chat", "efforts": ["high"]}
    )
    key = next(r["id"] for r in entries if r["model"] == "lab-chat")
    ghost.chat_model(chat, key, effort="high")
    check(life._resolve_chat_model_settings(chat)[:2] == (key, "high"), "model")
    check(not life.chats.meta("main").get("model"), "main override")
    return chat, key


def places(life):
    store = life.chats
    rooms = []
    for place in ("left", "right"):
        data = {"chat": "private:owner", "owner": True, "text": place}
        chat, how = life._chat_of(place, {"data": data})
        check(chat == "main" and how["channel"] == place, "owner route")
        store.record(chat, "event", kind="message", place=place, data=data)
        room, _ = life._chat_of(place, {"data": dict(data, owner=False)})
        rooms.append(room)
        store.record(room, "event", kind="message", place=place, data={"text": "first"})
    check(
        [r["place"] for r in store.read("main") if r["event"] == "event"] == ["left", "right"],
        "origin",
    )
    first = store.read(rooms[0])[-1]["seq"]
    last = store.record(rooms[0], "event", kind="message", data={"text": "second"})["seq"]
    counts = []
    for through in (first, last):
        store.opened(rooms[0], through)
        counts.append([store.meta(room)["unread"] for room in rooms])
    check(counts == [[2, 1], [0, 1]], "read boundaries")
    owner_counts = []
    for record in store.read("main"):
        if record["event"] == "event":
            store.opened("main", record["seq"])
            owner_counts.append(store.meta("main")["unread"])
    check(owner_counts == [2, 0] and store.meta(rooms[1])["unread"] == 1, "owner read scope")
    return counts, owner_counts


def recovery(life, chat, now):
    account = SimpleNamespace(
        day=lambda: {"daily_budget": 0, "daily_calls": 1, "unpriced_calls": 1}
    )
    with patch.object(life.identity, "account", return_value=account):
        life._sleep_check()
    check(life.asleep_since == now, "sleep")
    life._shutdown_interrupted = [{"chat": chat, "whose": "owner", "text": "continue review"}]
    life._persist()


def compact_history():
    from harness.runtime.decision.model import ScriptedChat
    from harness.sdk import saved_conversation
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.session import Session

    model = ScriptedChat(["Review the release"])
    session = Session(Identity("summary"), model)
    try:
        messages = [
            {"role": role, "content": f"{role} {i}"}
            for i in range(4)
            for role in ("user", "assistant")
        ]
        session.run_dir.mkdir(parents=True, exist_ok=True)
        (session.run_dir / "conversation.json").write_text(
            json.dumps({"schema_version": 1, "messages": messages}), encoding="utf-8"
        )
        done = session.compact("retain the next action")
        kept = saved_conversation(session.run_dir)["messages"]
        check(done["compacted"] and model.calls == 1, "manual compact")
        check(session.state["summary"] == "Review the release" and kept == messages[-2:], "tail")
        return {"before": len(messages), "after": len(kept), "scripted_calls": model.calls}
    finally:
        session.close()


def exercise() -> dict:
    for key in ("HOME", "USERPROFILE", "HARNESS_DATA", "HARNESS_HOME"):
        path = Path(os.environ.get(key, ""))
        if not path.is_absolute() or not path.resolve().is_relative_to(Path.cwd()):
            raise ValueError("disposable native lab required")

    from harness_agent.frontends import Client
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life
    from harness_agent.sdk import Ghost

    now = 1700000000
    with ExitStack() as stack, patch.object(Thread, "start"), patch.object(Identity, "live"):

        def fresh():
            life = Life(Identity("default"), clock=lambda: now, orient_on_start=False)
            stack.callback(life.chats.close)
            return life

        life = fresh()
        transport = LocalTransport(life)
        ghost = Ghost("default")
        stack.enter_context(
            patch.object(Ghost, "_client", return_value=Client("default", host=transport))
        )
        chat, model = lifecycle(ghost, life)
        unread, owner_counts = places(life)
        recovery(life, chat, now)
        life.chats.close()
        restored = transport.life = fresh()
        check(restored.asleep_since == now, "persisted sleep")
        restored._sleep_check()
        sleep_events = [
            r["event"] for r in restored.chats.read("main") if r["event"] in ("asleep", "awake")
        ]
        check(sleep_events == ["asleep", "awake"] and not restored.asleep_since, "awake")
        jobs = restored._recover_interrupted()
        check(
            len(jobs) == 1
            and jobs[0].chat == chat
            and jobs[0].data["resume_events"][0]["interrupted_request"] == "continue review",
            "resume",
        )
        check(not restored._recover_interrupted(), "duplicate resume")
        check(restored._resolve_chat_model_settings(chat)[:2] == (model, "high"), "model replay")
        events = [
            {"kind": "message", "place": "left", "time": now - age, "data": {"text": text}}
            for age, text in ((3601, "past-message"), (3600, "boundary"))
        ]
        with patch.object(restored.identity, "settings", return_value={"stale_hours": 1}):
            recent, summary = restored._split(events)
        check(
            recent == events[1:] and "past-message" in summary and "boundary" not in summary,
            "stale split",
        )
        ghost.delete_chat(chat)
        check(
            chat not in restored.chats.ids() and all(r["chat"] != chat for r in ghost.chats()),
            "delete",
        )
        return {
            "compact": compact_history(),
            "unread": unread,
            "owner_unread": owner_counts,
            "sleep_events": sleep_events,
            "resumed": len(jobs),
            "summary": summary,
            "model": model,
            "deleted": chat not in restored.chats.ids(),
            "transport": "in_process",
        }
