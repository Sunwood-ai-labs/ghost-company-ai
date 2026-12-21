"""Offline queue probe. Caller supplies a fresh, isolated Harness home."""

from contextlib import ExitStack
from threading import Event, Thread
from unittest.mock import Mock, patch


def check(condition, label):
    if not condition:
        raise AssertionError(label)


def board_probe(life):
    from harness_agent.runtime.life import MAIN

    def action(op, **fields):
        return life.task_board_action(MAIN, dict(op=op, **fields))

    item = action("add", task_id="probe", task_name="probe", audience="private")["task"]
    version = item["version"]
    update = {"task_id": "probe", "expected_version": version}
    check(
        action("update", **update, state="running")["task"]["state"] == "running",
        "state",
    )
    check(action("update", **update, state="failed").get("stale"), "conflict")
    check(
        action("add", task_id="visible", task_name="visible", audience="shared")["ok"],
        "add",
    )
    shared = life.task_board.project(trust="external_shared")
    check({row["task_id"] for row in shared} == {"visible"}, "audience")
    check(
        {row["task_id"] for row in action("list")["tasks"]} == {"visible", "probe"},
        "owner",
    )
    life.task_board.outbox.claim("probe", 1)
    steps = action("outbox", task_id="probe")["steps"]
    check(len(steps) == 1 and steps[0]["state"] == "claimed", "outbox")


def texts(life, chat):
    return [row["text"] for row in life.queue(chat)["queued"]]


def interrupt_probe(life, a, b):
    from harness.sdk import Problem
    from harness_agent.runtime.session import Session

    first = life._next(a)
    second = life._next(b)
    check(first.data["text"] == "priority" and second.data["text"] == "other", "dispatch")
    check(texts(life, a) == ["edited"] and not texts(life, b), "separate")
    try:
        life.queue_change(a, "remove", id=first.id)
    except Problem as error:
        check(error.code == "started", "started")
    else:
        raise AssertionError("running message removed")

    # Real Session methods with a recording TaskRun endpoint, no model or kernel.
    session = Session.__new__(Session)
    session.job = first
    session._in_turn = True
    session._ready_event = Event()
    session._ready_event.set()
    session.experience = session.chat = None
    session._event = Mock(return_value={})
    run = session._task_run = Mock(status="RUNNING")
    life.sessions[a] = session
    life.busy.add(a)
    check(life.steer(a, "additional")["steered"], "steer")
    run.send_message.assert_called_once()
    check(run.send_message.call_args.args[0].endswith("additional"), "notice")
    run.cancel.assert_not_called()
    check(not first.stopped and texts(life, a) == ["edited"], "no interruption")
    stopped = life.stop(a, hold=True)
    check(stopped["stopped"] and stopped["held"] and first.stopped, "stop")
    run.cancel.assert_called_once_with(force=False)
    check(not second.stopped and life.queue(b)["running"]["id"] == second.id, "stop scope")
    check(not life.queue_change(a, "clear")["held"] and not texts(life, a), "clear")


def exercise() -> dict:
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life

    def fresh():
        return Life(Identity("default"), orient_on_start=False)

    # Suppress background execution and process ownership, not persistence or replay.
    with (
        ExitStack() as stack,
        patch.object(Thread, "start"),
        patch.object(Identity, "live"),
    ):
        life = fresh()
        stack.callback(life.chats.close)
        a, b = life.chats.new("alpha"), life.chats.new("beta")
        life.chat_change(a, "rename", title="renamed")
        check(life.chats.meta(a)["title"] == "renamed", "rename")
        for action, key, expected in (
            ("pin", "pinned", True),
            ("unpin", "pinned", False),
            ("archive", "archived", True),
            ("unarchive", "archived", False),
        ):
            life.chat_change(a, action)
            check(life.chats.meta(a)[key] is expected, action)
        disposable = life.chats.new("discard")
        life.chat_change(disposable, "delete")
        check(not life.chats.exists(disposable), "delete")
        life.pause()
        life.pause_own(True)
        check(life.paused and life.paused_own, "pause")
        for message in ("original", "remove", "priority"):
            life.say(a, message)
        life.steer(b, "other")
        check(texts(life, a) == ["original", "remove", "priority"], "fifo")
        x, y, z = life.queue(a)["queued"]
        life.queue_change(a, "edit", id=x["id"], text="edited")
        life.queue_change(a, "remove", id=y["id"])
        check(life.stop(a, hold=True)["held"], "hold")
        check(not life.queue_change(a, "send_now", id=z["id"])["held"], "send now")
        check(
            texts(life, a) == ["priority", "edited"] and texts(life, b) == ["other"],
            "order",
        )
        life.stop(a, hold=True)
        life.chats.close()
        restored = fresh()
        stack.callback(restored.chats.close)
        restored.start()
        check(restored.paused and restored.paused_own, "pause replay")
        check(restored.queue(a)["held"] and not restored.queue(b)["held"], "hold replay")
        check(
            texts(restored, a) == ["priority", "edited"] and texts(restored, b) == ["other"],
            "replay",
        )
        check([m["id"] for m in restored.queue(a)["queued"]] == [z["id"], x["id"]], "ids")
        restored.resume()
        check(not restored.paused and restored.paused_own, "independent pause")
        restored.pause_own(False)
        check(not restored.paused_own, "resume own")
        check(not restored.queue_change(a, "resume")["held"], "resume")
        board_probe(restored)
        interrupt_probe(restored, a, b)
    return {
        "chats": 2,
        "restored_messages": 3,
        "dispatched": 2,
        "tasks": 2,
        "outbox_claims": 1,
        "steer_endpoint": "recording_stub",
        "workers_started": False,
    }
