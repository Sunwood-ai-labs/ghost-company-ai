"""Probe upstream calendar catch-up, owner rules and tick arbitration offline."""

import os
import sys
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch


def _check(ok, detail):
    if not ok:
        raise RuntimeError(f"native triggers: {detail}")


def _day(offset):
    # Calendar repeats in local wall time, including across UTC offset changes.
    return (datetime(2025, 1, 6, 12) + timedelta(days=offset)).timestamp()


def _calendar(life, repeat, latest, following, clock):
    from harness_agent.places.calendar import Calendar

    key = life.calendar.add("planned", _day(0), repeat=repeat, kind="reminder")["id"]
    life._calendar_due(life.clock())
    _check(not life.queues.get("main"), "early wake")
    clock.return_value = _day(15) + 60
    life.calendar = Calendar(life)
    late = life.calendar.add("backdated", _day(0), repeat=repeat, kind="reminder")["id"]
    life._calendar_due(life.clock())
    (job,) = life.queues["main"]
    _check(job.data.get("entry") == key, "wrong queued entry")
    (event,) = life.waiting["main"]
    _check(event["kind"] == "calendar.due", "wrong event")
    occurrence = event["data"]
    _check(occurrence["id"] == key and occurrence["due_at"] == _day(latest), occurrence)
    life.calendar = Calendar(life)
    life._calendar_due(life.clock())
    _check(not life.calendar.peek_due(life.clock()), "still due")
    wakes = [row for row in life.chats.read("main") if row["event"] == "wake_queued"]
    _check(len(wakes) == 1 and len(life.queues["main"]) == 1, "duplicate wake")
    _check(not life.calendar.peek_due(_day(following or 30) - 1), "unexpected recurrence")
    upcoming = life.calendar.peek_due(_day(following or 30))
    _check(len(upcoming) == (2 if following else 0), upcoming)
    _check(all(row["due_at"] == _day(following) for row in upcoming), upcoming)
    _check({r["id"] for r in upcoming} == ({key, late} if following else set()), upcoming)

    def offset(timestamp):
        return (datetime.fromtimestamp(timestamp) - datetime.fromtimestamp(_day(0))).days

    return offset(occurrence["due_at"]), offset(upcoming[0]["due_at"]) if upcoming else None


def _removal_memory(life):
    key = "calendar: agent plan"
    entry = life.calendar.add("agent plan", _day(20), by="agent")["id"]
    states = [key in life.identity.memory()["entries"]]
    life.calendar.remove(entry, by="owner")
    states.append(key in life.identity.memory()["entries"])
    life.calendar.restore(entry)
    states.append(key in life.identity.memory()["entries"])
    _check(states == [False, True, False], states)
    return states


def _owner(life):
    from harness_agent.tree.reactions import Tree

    life.levels["main"] = "owner"
    rule = {
        "name": "lab_alert",
        "parent": "dispatch",
        "when": {
            "all": [
                {"event": "lab.alert"},
                {"fact": "hour", "gte": 9},
                {"fact": "battery", "above": 20},
            ]
        },
        "do": {"wake": True},
    }
    result = life.owner_reaction("main", rule)
    _check("added" in result, result)
    tree = Tree(life.identity)
    _check(tree.node("lab_alert")["origin"]["by"] == "owner", "owner provenance")
    matches = []
    for kind, hour, battery in (
        ("lab.other", 9, 21),
        ("lab.alert", 8, 21),
        ("lab.alert", 9, 20),
        ("lab.alert", 9, 21),
    ):
        view = {"event": {"kind": kind}, "facts": {"hour": hour, "battery": battery}}
        taken = tree.judge(view, record_use=False)
        matches.append(bool(taken and taken["node"] == "lab_alert" and taken["answer"]["wake"]))
    _check(matches == [False, False, False, True], matches)
    return matches


def _arbitration():
    from harness_agent.runtime.maintenance import arbitrate_tick

    # Fixed candidate decisions, as supplied by judge_situations. No skill execution.
    candidates = [
        {"node": "maintenance", "answer": {"skill": "builtin.update_memory"}},
        {"node": "dispatch", "answer": {"wake": True}},
        {"node": "stop", "answer": {"stop": True}},
    ]
    selected = [
        [item["node"] for item in arbitrate_tick(candidates[:size]).selected] for size in (1, 2, 3)
    ]
    _check(selected == [["maintenance"], ["dispatch"], ["stop"]], selected)
    return selected


def exercise() -> dict:
    for key in ("HOME", "USERPROFILE", "HARNESS_DATA", "HARNESS_HOME"):
        path = Path(os.environ.get(key, ""))
        if not path.is_absolute() or not path.resolve().is_relative_to(Path.cwd()):
            raise ValueError("disposable native lab required")
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise ValueError("isolated native child required")

    from harness.runtime.decision.model import ScriptedChat
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life
    from harness_agent.tree.tree_git import git_available

    _check(not git_available(), "Git must be absent")
    catch_up = {}
    next_days = {}
    with patch.object(Thread, "start"):
        for repeat, latest, following in ((None, 0, None), ("daily", 15, 16), ("weekly", 14, 21)):
            name = repeat or "once"
            clock = Mock(return_value=_day(0) - 60)
            life = Life(
                Identity(name),
                model=lambda: ScriptedChat([]),
                clock=clock,
                orient_on_start=False,
            )
            with closing(life.chats):
                catch_up[name], next_days[name] = _calendar(life, repeat, latest, following, clock)

                if repeat is None:
                    matches = _owner(life)
                    memory = _removal_memory(life)
    return {
        "catch_up_days": catch_up,
        "next_days": next_days,
        "owner_matches": matches,
        "removal_memory": memory,
        "selected": _arbitration(),
        "dispatch": "queued only, no worker or model turn",
        "inputs": "fixed clock, structured owner rule, facts and arbitration candidates",
    }
