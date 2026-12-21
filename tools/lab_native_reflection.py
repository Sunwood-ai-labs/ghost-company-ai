"""One synchronous dream and morning digest in the disposable native lab."""

import json
import os
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from threading import Thread
from unittest.mock import patch


def _check(value, stage):
    if not value:
        raise RuntimeError(f"native reflection failed at {stage}")


def _modes(identity, learning):
    from harness.runtime.learning.learner import candidate

    item = candidate("skill", "sample", "def sample(): return 7", origin="hand")
    learning.learner().admit(item, "proposed")
    visible = {}
    for mode in ("off", "frozen", "review_first", "replay_always", "on"):
        identity.set_section("learning", {"mode": mode})
        _check(learning.mode() == mode, "mode readback")
        visible[mode] = any(row["name"] == "sample" for row in learning.skills())
        _check(visible[mode] == (mode != "off"), "skill visibility")
    undo = learning.undo("sample")
    _check(undo.get("removed") and learning.learner().index()[item.key].get("removed"), "undo")
    _check(not any(row["name"] == "sample" for row in learning.skills()), "after undo")
    return {"visible": visible, "undone": undo["undone"]}


def _run(life, now, model):
    from harness_agent.places.calendar import Calendar
    from harness_agent.tree.policy_compiler import replay_check

    cal = life.calendar
    cal.log(kind="turn", who="own", time=now - 1500, title="Sort sample", outcome="done")
    cal.log(kind="turn", who="owner", time=now - 900, title="Denied sample", refused=True)
    cal.log(kind="asleep", start=now - 500, end=now - 100, title="Rest")
    rows = cal.week(now - 1800, now)["entries"]
    history = [(row["kind"], row["refused"]) for row in rows]
    _check(history == [("turn", False), ("turn", True), ("asleep", False)], "week")

    life.tree.add("desktop", {"fact": "working_in", "has": "desktop"}, None, about="desktop")
    dream = life.learning.dream()
    proposal = dream["proposal"]
    memory = life.identity.memory()["entries"]["sample_hint"]["text"]
    _check(memory.strip() == "Sort by date", "memory")
    _check(life.tree.node("wait for owner")["parent"] == "desktop", "reaction")
    practice = [i["what"] for i in life.intentions if i["kind"] == "practice"]
    _check(practice == ["practise: sort samples"], "practice")
    path = life.identity.directory / "DREAMS.md"
    before = path.read_text(encoding="utf-8")
    _check("## Dreaming" in before and cal.morning_due(now), "dream")
    summary = cal.record_summary(now)["text"]
    after = path.read_text(encoding="utf-8")
    chat = [r["text"] for r in life.chats.read("main") if r["event"] == "summary"]
    _check(after.startswith(before.rstrip()) and summary in after[len(before) :], "append")
    _check(chat == [summary] and not Calendar(life).morning_due(now), "morning")
    _check(
        all(t in summary for t in ("Sort sample", "Refused by the safety layer: 1", "Asleep:")),
        "digest contents",
    )

    # Policy traces exercise the reaction gate, not a Python skill's own test.
    traces = [
        {"event_kind": "folder.changed", "place": "repo", "scope": "world", "decision": d}
        for d in ("silent_done", "replied", "silent_done")
    ]
    gate = replay_check({"event": "folder.changed", "place": "repo"}, {"nothing": True}, traces)
    _check(not gate["ok"] and gate["matched"] == 3 and gate["agreed"] == 2, "replay")
    return {
        "history": history,
        "proposal": sorted(proposal),
        "practice": practice,
        "memory": memory.strip(),
        "summary": summary,
        "summary_copies": len(chat) + after[len(before) :].count(summary),
        "model_calls": model.calls,
        "policy_replay": {k: gate[k] for k in ("matched", "agreed", "ok")},
        **_modes(life.identity, life.learning),
    }


def exercise() -> dict:
    base = Path.cwd().resolve()
    if not base.name.startswith("native-reflection-"):
        raise ValueError("disposable native reflection home required")
    for key, child in (
        ("HOME", ""),
        ("USERPROFILE", ""),
        ("HARNESS_HOME", "packages"),
        ("HARNESS_DATA", "harness"),
    ):
        path = Path(os.environ.get(key, ""))
        if not path.is_absolute() or path.resolve() != base / child:
            raise ValueError("disposable native reflection home required")

    from harness.runtime.decision.model import ScriptedChat
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life

    now = datetime(2026, 12, 21, 10).timestamp()
    reply = {
        "memory": {"key": "sample_hint", "text": "Sort by date"},
        "practice": {"what": "sort samples"},
        "reaction": {
            "name": "wait for owner",
            "under": "desktop",
            "about": "wait after refused input",
            "when": {"outcome": ["refused"], "verb": "desktop.input"},
            "do": {"nothing": True},
        },
    }
    model = ScriptedChat([json.dumps(reply)])
    with ExitStack() as stack, patch.object(Thread, "start"), patch("time.time", return_value=now):
        identity = Identity("reflection")
        identity.set_section("learning", {"mode": "on"})
        # A new calendar suppresses the first morning. Seed yesterday's digest.
        (identity.directory / "calendar-state.json").write_text(
            json.dumps({"morning": "2026-12-20", "summarized": now - 86400}), encoding="utf-8"
        )
        life = Life(identity, model=lambda: model, clock=lambda: now, orient_on_start=False)
        stack.callback(life.chats.close)
        life.review_model = lambda: model
        return _run(life, now, model)
