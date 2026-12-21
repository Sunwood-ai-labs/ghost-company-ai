"""Exercise the official first-run model picker with scripted input and an offline ACP provider."""

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

_METHODS = [
    {"id": "browser", "name": "Browser", "description": "Open page"},
    {"id": "device", "name": "Device", "description": "Use code"},
]


def _scenario(directory, case):
    from harness import extensions, model_list, onboarding, providers
    from harness.tui import first

    directory.mkdir()
    provider = f"acp:fixture-{case}"
    events = []
    errors = []
    signed_in = False
    visits = 0

    class Adapter:
        def __init__(self, name, path, **kwargs):
            self.capabilities = {}
            if name != provider:
                raise AssertionError(name)

        def open(self, *args):
            events.append("probe")
            if case == "quota":
                raise RuntimeError("quota reached")
            if not signed_in:
                raise RuntimeError("401 login required")

        def close(self):
            pass

    def authenticate(name, method):
        nonlocal signed_in
        if name != provider:
            raise AssertionError(name)
        if method is None:
            events.append("methods")
            return [] if case == "empty" else _METHODS
        events.append(method)
        if case == "denied" or method != "device":
            raise ValueError("fixture rejected")
        signed_in = True
        return {"signed_in": True, "method": method}

    plugin = SimpleNamespace(
        agents=lambda: [{"id": provider, "kind": "acp", "installed": True, "name": "Fixture"}],
        conversation_runner=object(),
        agent_ready=lambda name, log: None,
        agent_sign_in=authenticate,
        session_adapter=Adapter,
    )

    def select(title, rows, **kwargs):
        nonlocal visits
        if title == "Model source":
            visits += 1
            return rows.index("Fixture\tinstalled") if visits == 1 else None
        if title != "Sign in to Fixture?" or rows != [
            "Browser\tOpen page",
            "Device\tUse code",
            "Not now",
        ]:
            raise AssertionError((title, rows))
        events.append("menu")
        return 2 if case == "cancel" else 1

    def wait(text, function):
        # Drive the terminal's callback synchronously, bounding unexpected retry loops.
        if len(events) > 8:
            raise KeyboardInterrupt
        try:
            return function(lambda message: None)
        except onboarding.Problem as error:
            errors.append(error.code)
            raise

    with (
        patch.object(extensions, "modules", return_value=[plugin]),
        patch.object(providers, "which_agent", return_value=None),
        patch.object(onboarding, "local_models", return_value=[]),
        patch.object(first, "select", select),
        patch.object(first, "wait", wait),
        patch.object(first, "say", lambda *parts: None),
    ):
        try:
            entry = first.model_step(directory)
            chosen = onboarding.chosen(directory)
            saved = [row["provider"] for row in model_list.models(directory)]
        finally:
            onboarding.invalidate_offered(provider)
    result = {
        "events": events,
        "errors": errors,
        "visits": visits,
        "returned": entry and entry["provider"],
        "chosen": chosen and chosen["provider"],
        "saved": saved,
    }
    expected = provider if case == "success" else None
    if (
        result["returned"] != expected
        or result["chosen"] != expected
        or saved != ([expected] if expected else [])
        or visits != (1 if expected else 2)
    ):
        raise AssertionError(result)
    return result


def exercise() -> dict:
    for key in ("HOME", "HARNESS_HOME", "HARNESS_DATA"):
        if not os.environ.get(key) or not Path(os.environ[key]).resolve().is_relative_to(
            Path.cwd()
        ):
            raise ValueError("disposable home required")
    root = Path(os.environ["HARNESS_DATA"])
    return {
        case: _scenario(root / case, case)
        for case in ("success", "denied", "cancel", "empty", "quota")
    }
