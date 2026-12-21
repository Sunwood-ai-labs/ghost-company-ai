"""One synchronous upstream Calendar wake in the isolated native lab."""

import os
from contextlib import ExitStack
from pathlib import Path
from threading import Thread
from unittest.mock import patch


def _check(ok, message):
    if not ok:
        raise RuntimeError(message)


def exercise() -> dict:
    for key in ("HOME", "USERPROFILE", "HARNESS_DATA", "HARNESS_HOME"):
        path = Path(os.environ.get(key, ""))
        if not path.is_absolute() or not path.resolve().is_relative_to(Path.cwd()):
            raise ValueError("disposable native lab required")

    from harness.runtime.decision.model import ScriptedChat
    from harness_agent.memory.state import Identity
    from harness_agent.places.calendar import Calendar
    from harness_agent.runtime.life import Life

    at = 1700000000
    now = at - 60
    receipt = "Local calendar receipt"
    model = ScriptedChat([])
    with ExitStack() as stack, patch.object(Thread, "start"):
        life = Life(Identity("due"), model=lambda: model, clock=lambda: now, orient_on_start=False)
        stack.callback(life.chats.close)
        title = "Local calendar probe"
        key = life.calendar.add(title, at, repeat="daily", kind="reminder", by="owner")["id"]
        counts = []

        def inspect_due():
            life._calendar_due(now)
            counts.append(sum(r["event"] == "wake_queued" for r in life.chats.read("main")))

        inspect_due()
        now = at
        inspect_due()
        _check(counts == [0, 1] and len(life.queues["main"]) == 1, f"dispatch {counts}")
        job = life._next("main")
        _check(job.data.get("entry") == key, "wrong wake")
        # Supply the real dequeued job, then end the worker before it waits for more.
        session = life._session("main")
        stack.callback(session.close)
        prompts = []

        def record_turn(prompt, **options):
            prompts.append(prompt)
            _check(title in prompt and options["sender"] == "internal", "wrong prompt")
            sent = life.send_message("main", {"text": receipt})
            _check(sent.get("ok"), "local send failed")
            return receipt

        with (
            patch.object(life, "_next", side_effect=[job, None]),
            patch.object(session, "_execute_turn", side_effect=record_turn),
        ):
            life._work("main")
        life.calendar = Calendar(life)
        inspect_due()
        (saved,) = life.calendar.entries
        _check(saved["done_through"] == at and saved["outcome"] == receipt, "writeback")
        (upcoming,) = life.calendar.peek_due(at + 26 * 3600)
        _check(upcoming["id"] == key and upcoming["due_at"] > at, "missing recurrence")
        life.calendar.remove(key)
        life.calendar = Calendar(life)
        now = upcoming["due_at"]
        inspect_due()
        rows = life.chats.read("main")
        replies = [r["text"] for r in rows if r["event"] == "reply"]
        history = life.calendar.happened(at, now)
        _check(counts == [0, 1, 1, 1] and not life.queues.get("main"), "duplicate wake")
        _check(not life.calendar.entries, "cancel failed")
        _check(replies == [receipt], f"reply mismatch {job.result!r}")
        _check(len(prompts) == 1 and len(history) == 1, "unexpected turn count")
        (turn,) = history
        _check(
            turn["kind"] == "turn" and title in turn["title"] and turn["outcome"] == "done",
            f"history mismatch {turn}",
        )
        return {
            "handler": "Life._calendar_due",
            "model": "recording Session._execute_turn stub",
            "model_turns": len(prompts),
            "workers_started": False,
            "entry": key,
            "due_at": at,
            "calendar_outcome": saved["outcome"],
            "cancelled_due_at": now,
            "clock": "fixed",
            "dispatch": "synchronous single job",
            "wake_counts": counts,
            "replies": replies,
            "history": history,
            "cancelled": True,
        }
