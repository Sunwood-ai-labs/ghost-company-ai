"""Offline probes for The Harness 0.93.0 in the caller's isolated home."""

import os
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch


def _expect(actual, expected):
    if actual != expected:
        raise AssertionError(f"native rights check: {actual!r} != {expected!r}")


def _policy():
    from harness.runtime.safety import approval, authority
    from harness_agent.places.places import proactive

    level = authority.turn_level(["owner", "own", "other"])
    _expect(level, "other")
    for in_chat, expected in [(True, "allow"), (False, "refuse")]:
        _expect(authority.check(level=level, effect="change", in_chat=in_chat)[0], expected)
    _expect(authority.check(level=level, effect="send")[0], "refuse")
    effects = []
    for verb in ("email", "deploy", "checkout", "remove_file", "oauth"):
        effect = approval.classify_effect({"kind": verb})
        effects.append(effect)
        verdict = authority.check(level="owner", effect=effect)[0]
        _expect(verdict, "refuse" if verb == "oauth" else "approve")
    _expect(effects, ["send", "publish", "pay", "delete", "login"])

    place = {"id": "room", "proactive": "do"}
    restricted = SimpleNamespace(settings_section=lambda section: {"room": {"proactive": "learn"}})
    modes = [
        proactive(restricted, place),
        proactive(SimpleNamespace(), place),
        proactive(restricted, {"id": "quiet", "proactive": "off"}),
    ]
    _expect(modes, ["learn", "do", "off"])
    for mode, expected in zip(
        modes, [("allow", "refuse"), ("allow", "allow"), ("refuse", "refuse")], strict=True
    ):
        _expect(
            tuple(
                authority.check(level="own", effect=e, proactive=mode)[0]
                for e in ("read", "change")
            ),
            expected,
        )
    return {"mixed_level": level, "effects_checked": len(effects), "proactive_modes": len(modes)}


def _approvals(directory):
    import time
    from threading import Event

    from harness_agent.safety.approvals import Approvals, parse

    life = SimpleNamespace(
        identity=SimpleNamespace(directory=directory, id="sample", name="Sample"),
        clock=time.monotonic,
        chats=SimpleNamespace(record=lambda *args, **kwargs: None),
        current={},
        stopping=lambda chat: None,
        closing=Event(),
        places={},
        channel_kinds={},
    )
    queue = Approvals(life)
    decisions = []

    def capture(action, payload, target):
        _expect((action, target), ("send", "private:owner"))
        code = payload["text"].split()[0]
        first = parse(f"{code} {reply}")
        second = parse(f"{code} {opposite}")
        _expect(first, (code, reply == "approve"))
        _expect(second, (code, reply != "approve"))
        decisions.extend([queue.answer(*first), queue.answer(*second)])
        return {"end": "done"}

    life.tell = lambda *args: None
    life.places["lab"] = SimpleNamespace(id="lab", row={"owner": "owner"}, online=True, act=capture)
    life.channel_kinds["lab"] = {"messages": {"send": "send"}}
    for reply, opposite, state in [
        ("approve", "reject", "approved"),
        ("reject", "approve", "rejected"),
    ]:
        result = queue.ask("room", "Example", effect="send", timeout=2)
        _expect(result[0], state)
        _expect(
            [(d["state"], d["handled_elsewhere"]) for d in decisions[-2:]],
            [(state, False), (state, True)],
        )
    life.places.clear()
    _expect(
        queue.ask("room", "Example", effect="send", timeout=0.01),
        ("cancelled", "nobody answered in time"),
    )
    _expect(queue.pending(), [])
    for kind in ("limit", "failed", "login"):
        queue.notify(kind, "Example", "Example")
    _expect(queue.notify("progress", "Example", "Example"), None)
    saved = Approvals(life)
    _expect([r["state"] for r in saved.rows], ["approved", "rejected", "cancelled"])
    kinds = [n["kind"] for n in saved.notifications()]
    _expect(kinds, ["approval"] * 3 + ["limit", "failed", "login"])
    return {
        "approval_cases": len(saved.rows),
        "late_answers": sum(d["handled_elsewhere"] for d in decisions),
        "notification_kinds": len(set(kinds)),
    }


def _budget(directory):
    from harness import spending
    from harness.runtime.decision.thoughts import Thought
    from harness.runtime.task.run import TaskRun

    account = spending.Account(directory)
    account.set_limits(2, 1, reserve=1)
    root = SimpleNamespace(account=account, parent=None, directory=directory, turn_whose="own")
    child = SimpleNamespace(parent=root, account=None)
    priced = SimpleNamespace(model="fixture", prices={"input": 10})
    free = SimpleNamespace(model="unpriced", plan=True)
    invoked = []
    refusals = []

    def invoke(thought):
        invoked.append(thought.chat.model)
        return SimpleNamespace(usage={"input_tokens": 100000})

    def run(task, model, blocked=False):
        context = TaskRun._spending(task)
        _expect(context["account"] is account, True)
        before = len(invoked)
        thought = Thought("lab", "lab", model, "", [], timeout=2, invoke=invoke, **context)
        try:
            thought.complete()
        except spending.SpendingLimit:
            if not blocked:
                raise
            _expect(len(invoked), before)
            refusals.append(model.model)
        else:
            _expect(blocked, False)
            _expect(len(invoked), before + 1)

    run(child, priced)
    _expect(account.day()["own_usd"], 1)
    run(root, priced, blocked=True)
    root.turn_whose = "owner"
    run(root, priced)
    run(child, priced, blocked=True)
    run(child, free)
    run(root, free, blocked=True)
    account.raise_today(3)
    run(child, priced)
    run(root, priced, blocked=True)
    saved = spending.Account(directory)
    _expect(
        [row["basis"] for row in saved.calls()], ["estimated", "estimated", "plan", "estimated"]
    )
    spans = [saved.span(name) for name in ("today", "week", "month")]
    _expect([len(span["days"]) for span in spans], [1, 7, 30])
    for span in spans:
        _expect((span["calls"]["total"], span["cost_usd"]), (4, 3))
    tomorrow = (date.fromisoformat(spans[0]["end"]) + timedelta(days=1)).isoformat()
    with patch.object(spending, "today", return_value=tomorrow):
        next_day = saved.day()
        _expect((next_day["calls"], next_day["daily_budget"], next_day["raised"]), (0, 2, False))
        saved.check(priced)
        saved.check(free)
    return {
        "fixture_calls": len(invoked),
        "estimated_usd": spans[0]["cost_usd"],
        "blocked_before_invoke": len(refusals),
        "span_days": [len(span["days"]) for span in spans],
        "next_day_calls": next_day["calls"],
    }


def exercise() -> dict:
    """Requires the runner's temporary HARNESS_HOME and HARNESS_DATA."""
    with TemporaryDirectory(dir=os.environ["HARNESS_HOME"]) as tmp:
        directory = Path(tmp)
        return {**_policy(), **_approvals(directory), **_budget(directory / "account")}
