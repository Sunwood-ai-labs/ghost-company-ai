"""Offline native usage CLI, budget and autonomy probes with synthetic call records."""

import json
import os
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch


def _check(actual, expected):
    if actual != expected:
        raise AssertionError(f"native spending: {actual!r} != {expected!r}")


def _identity(root, name):
    from harness_agent.memory.state import Identity

    # Bypass provisioning and migrations. Settings and accounts still use native files.
    bot = object.__new__(Identity)
    bot.id, bot.directory, bot.config = name, root / name, {}
    bot.directory.mkdir(exist_ok=True)
    bot.model_provider = lambda entry_id=None: "fixture"
    return bot


def _autonomy(one, two):
    from harness_agent.runtime.life import Life

    life = object.__new__(Life)
    life.identity, life.paused_own, life.channel_kinds = one, False, {}
    modes = {}
    for mode in ("on", "learn_only", "off"):
        one.set_setting("proactive", mode)
        modes[mode] = [life.proactive_allows(p) for p in ("act", "learn")]
    _check(modes, {"on": [True, True], "learn_only": [False, True], "off": [False, False]})
    one.set_setting("proactive", "on")
    one.set_section("spaces", {"quiet": {"proactive": "off"}})
    life.places = {
        key: SimpleNamespace(kind="space", row={"kind": "space", "id": key, "proactive": "do"})
        for key in ("quiet", "active")
    }
    scopes = [life._event_scope(key, "message", {}) for key in life.places]
    life.identity = two
    scopes.append(life._event_scope("quiet", "message", {}))
    _check(scopes, ["muted", "world", "world"])
    return {"proactive": modes, "scopes": scopes}


def _usage(root, *args, status=0):
    from harness_agent import cli

    out, err = StringIO(), StringIO()
    with (
        patch.object(cli, "open_identity", side_effect=lambda name: _identity(root, name)),
        redirect_stdout(out),
        redirect_stderr(err),
    ):
        code = cli.usage(["--identity", "one", "--json", *args])
    _check((code, err.getvalue() if code != status else ""), (status, ""))
    if status:
        _check("raise it above" in err.getvalue(), True)
        return None
    result = json.loads(out.getvalue())
    _check(result["identity"], "one")
    return result


def _lower_budget(root, one, model):
    from harness import spending
    from harness.runtime.decision.thoughts import Thought
    from harness.runtime.task.run import TaskRun

    def unexpected_call(thought):
        raise AssertionError("child invoked model at lowered cap")

    lowered = _usage(root, "--budget", "2")["today"]
    _check((lowered["daily_budget"], lowered["cost_usd"]), (2, 2))
    parent = SimpleNamespace(account=one.account(), directory=one.directory, turn_whose="owner")
    child = SimpleNamespace(parent=parent, account=None)
    context = TaskRun._spending(child)
    _check(context["source"]["whose"], "owner")
    try:
        Thought(
            "lab", "lab", model, "", [], timeout=2, invoke=unexpected_call, **context
        ).complete()
    except spending.SpendingLimit:
        _check(one.account().day()["calls"], 1)
    else:
        raise AssertionError("expected child spending limit")
    _usage(root, "--budget", "3")
    return lowered["daily_budget"]


def _ledger(root, one, two):
    from harness import spending

    class Day(date):
        current = date(2026, 3, 2)

        @classmethod
        def today(cls):
            return cls.current

    one.set_setting("reserve", 1.0)
    two.set_setting("daily_budget", 9.0)
    model = SimpleNamespace(model="fixture", prices={"input": 10, "output": 20})
    with patch.object(spending, "Date", Day):
        _usage(root, "--budget", "3", "--calls", "4")
        account = one.account()
        # Last included / first excluded days for each rolling window.
        for age, amount in ((30, 11), (29, 7), (7, 5), (6, 3), (0, 2)):
            day = (Day.today() - timedelta(days=age)).isoformat()
            usage = (
                {"cost_usd": amount} if age else {"input_tokens": 100000, "output_tokens": 50000}
            )
            with patch.object(spending, "today", return_value=day):
                account.charge(model, usage, {"kind": "task", "id": "child", "whose": "own"})
        ranges = {}
        for name in ("today", "week", "month"):
            span = _usage(root, "--range", name)
            ranges[name] = [span["calls"]["total"], span["cost_usd"]]
            _check(span["by_source"][0]["id"], "child")
        _check(ranges, {"today": [1, 2], "week": [2, 5], "month": [4, 17]})
        bases = {row["basis"]: row["cost_usd"] for row in span["by_model"]}
        _check(bases, {"estimated": 2, "reported": 15})
        initial = span["today"]
        _check((initial["daily_calls"], initial["reserve"]), (4, 1))
        allowed = {who: account.refusal(model, whose=who) is None for who in ("own", "owner")}
        blocked_at = _lower_budget(root, one, model)
        raised = _usage(root, "--raise-today", "6")["today"]
        _usage(root, "--raise-today", "5", status=2)
        allowed["after_raise"] = one.account().refusal(model, whose="own") is None
        _check(allowed, {"own": False, "owner": True, "after_raise": True})
        _check(one.account().day()["daily_budget"], 6)
        other = two.account().day()
        _check((other["daily_budget"], other["calls"], other["raised"]), (9, 0, False))
        Day.current += timedelta(days=1)
        tomorrow = _usage(root)["today"]
        _check((raised["raised"], tomorrow["raised"], tomorrow["calls"]), (True, False, 0))
        budgets = [row["daily_budget"] for row in (initial, raised, tomorrow)]
        _check(budgets, [3, 6, 3])
        return {
            "ranges": ranges,
            "budget_usd": budgets,
            "allowed": allowed,
            "basis_usd": bases,
            "child_blocked_at_usd": blocked_at,
        }


def exercise() -> dict:
    for key in ("HARNESS_HOME", "HARNESS_DATA"):
        if not os.environ.get(key) or not Path(os.environ[key]).resolve().is_relative_to(
            Path.cwd()
        ):
            raise ValueError("disposable home required")
    with TemporaryDirectory(dir=os.environ["HARNESS_HOME"]) as tmp:
        root = Path(tmp)
        one, two = _identity(root, "one"), _identity(root, "two")
        return {**_autonomy(one, two), **_ledger(root, one, two)}
