"""Offline terminal lookup, settings persistence and desktop host argv construction."""

import json
import os
from pathlib import Path
from unittest.mock import patch


def _check(actual, expected):
    if actual != expected:
        raise AssertionError(f"native terminal: {actual!r} != {expected!r}")


def _aliases(root):
    from harness import settings, terminal

    commands = {word: terminal.find(word)[0] for word in ("ghost", "agent", "agents")}
    _check(commands, {"ghost": "ghost", "agent": "ghost", "agents": "agents"})
    names = [settings.split(f"{prefix}.daily_budget") for prefix in ("ghost", "agent")]
    _check(names, [("agent", "daily_budget")] * 2)
    values = []
    # Settings.get also queries OS login items. Force its documented unavailable fallback.
    with patch.object(settings, "_system", side_effect=OSError("offline lab")):
        store = settings.Settings(root)
        for prefix, budget in (("ghost", 12.5), ("agent", 7.25)):
            store.update({prefix: {"daily_budget": budget}})
            _check(settings.read(root), {"agent": {"daily_budget": budget}})
            values.append(settings.Settings(root).get()["agent"]["daily_budget"])
        store.reset("ghost", "daily_budget")
        _check(settings.read(root), {})
    _check(values, [12.5, 7.25])
    return {"commands": commands, "keys": names, "saved_budgets": values}


def _desktop():
    from harness.host import login

    # Supply the launcher's JSON as a fixture. No executable or login item is created.
    words = [r"C:\Lab Apps\検証\the-harness.exe", "--host"]
    flags = ["--data", os.environ["HARNESS_DATA"], "--home", os.environ["HARNESS_HOME"]]
    with patch.dict(os.environ, {"HARNESS_HOST_COMMAND": json.dumps(words)}):
        argv = login.command()
        _check(argv, words + flags)
        os.environ["HARNESS_HOST_COMMAND"] = '[""]'
        try:
            login.command()
        except ValueError:
            pass
        else:
            raise AssertionError("empty host executable accepted")
        del os.environ["HARNESS_HOST_COMMAND"]
        fallback = login.command()
        _check(fallback[1:], ["-m", "harness.host.login", "run", *flags])
    return {"host": argv[:2], "flags": argv[2::2], "fallback": fallback[1:4]}


def exercise() -> dict:
    for key in ("HARNESS_HOME", "HARNESS_DATA"):
        if not os.environ.get(key) or not Path(os.environ[key]).resolve().is_relative_to(
            Path.cwd()
        ):
            raise ValueError("disposable home required")
    return {**_aliases(Path(os.environ["HARNESS_DATA"])), **_desktop()}
