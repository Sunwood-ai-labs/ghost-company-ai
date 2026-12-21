"""Foreground, opt-in operator console for the verified upstream checkout."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path


def _address(path):
    """Never send a key to an address other than the upstream loopback listener."""
    if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
        raise ValueError("invalid local address")
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_size > 64 * 1024:
        raise ValueError("invalid address file")
    row = json.loads(path.read_bytes())
    if not isinstance(row, dict):
        raise TypeError("invalid host")
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})", str(row.get("url")))
    if (
        not match
        or int(match[1]) > 65535
        or type(row.get("pid")) is not int
        or row["pid"] < 1
        or not isinstance(row.get("token"), str)
        or not re.fullmatch("[a-zA-Z0-9_-]{1,256}", row["token"])
    ):
        raise ValueError("invalid local host")
    return row


def _catalog(onboarding, models):
    """Browsing ACP choices must not prepare clients, spawn adapters or trigger sign-in."""
    original = onboarding.offered

    def local(directory, provider, model=None, *args, **kwargs):
        if not onboarding.providers.is_agent(provider):
            return original(directory, provider, model, *args, **kwargs)
        path = Path(directory) / "models.json"
        rows = models._read(path) if path.is_file() else []
        choices = {}
        for row in rows:
            ident = row.get("model")
            if row.get("provider") != provider or not ident or row.get("enabled") is False:
                continue
            item = {"id": ident, "name": row.get("name") or ident}
            if row.get("efforts"):
                item["efforts"] = list(row["efforts"])
            choices[ident] = item
        return {
            "models": list(choices.values()),
            "current": None,
            "efforts": choices.get(model, {}).get("efforts", []),
        }

    return local


def _operator_assets(handler, app):
    """Serve two narrow UI fixes without modifying the verified installation."""
    # The first calendar response can draw results before the input timer fires.
    # When a hit is opened, its handler clears query. A late search() then runs
    # draw() with an empty query and dismisses the entry the user just opened.
    path = app / "js" / "calendar.js"
    script = path.read_bytes()
    old = b"asking = setTimeout(search, 200)"
    if script.count(old) != 1:
        raise ValueError("unexpected calendar asset")
    script = script.replace(
        old,
        b"const pending = query; asking = setTimeout(() => { "
        b"if (find.isConnected && pending === query) search() }, 200)",
    )
    # Remember a selection made by Simulate, even when its result strip is
    # cleared between trials. Keep a manually selected rule and any new draft.
    tree = app / "js" / "customizations.js"
    controls = tree.read_bytes()
    trial = b"const runSimulatePayload = async"
    select = b"if (simResult.primary) {"
    if controls.count(trial) != 1 or controls.count(select) != 1:
        raise ValueError("unexpected behavior tree asset")
    controls = controls.replace(trial, b"let previousHit = null; " + trial).replace(
        select,
        b"if (!simResult.primary && previousHit && selectedNode === previousHit "
        b"&& !addingNode && !treeOpMode) { selectedNode = null; treeDrawerOpen = false } "
        b"previousHit = simResult.primary?.name || null; " + select,
    )
    original = handler._file

    def serve(request, file, content_type):
        if file == path:
            return request._send_bytes(script, content_type)
        if file == tree:
            return request._send_bytes(controls, content_type)
        return original(request, file, content_type)

    return serve


def _skill_diff(learning, name):
    """Compare two UTF-8 sources in the operator process without changing stored revisions."""
    import difflib

    from harness.sdk import Revision
    from harness_agent.memory.learning import _slug

    library = learning.learner()
    key = f"skills/{_slug(name)}.py"
    row = library.index().get(key) or {}
    history = row.get("history") or []
    older = next(
        (
            item["revision"]
            for item in reversed(history)
            if item.get("revision") and item["revision"] != row.get("revision")
        ),
        None,
    )
    # This release returns Revision.source as bytes, but difflib expects text on both sides.
    before = Revision.read(library.directory, older).source.decode("utf-8") if older else ""
    current = learning.identity.library / key
    after = current.read_bytes().decode("utf-8") if current.is_file() else ""
    diff = difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True), "previous", "current"
    )
    return {"name": name, "history": history, "diff": "".join(diff)}


def _has_work(service):
    # Upstream's default keep_alive() treats an idle, registered Life as work.
    # In this console only, let HostServer time out when no jobs need the host.
    for life in service.active():
        with life._ready:
            if life.alive and (
                life.busy
                or life.current
                or life._queued
                or any(life.queues.values())
                or life.approvals.pending()
            ):
                return True
    return False


def _serve(serve, running, idle):
    if running is not None:
        raise ValueError("host already running")
    if not 10 <= idle <= 86400:
        raise ValueError("invalid idle timeout")
    return serve(port=0, idle=idle)


def main(action, idle=7200):
    from harness import model_list, onboarding
    from harness.host import Host, address_file
    from harness.host.server import serve

    here = Path.cwd()
    if not (
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and here == Path(os.environ["HOME"])
        and here / "harness" == Path(os.environ["HARNESS_DATA"])
        and here / "packages" == Path(os.environ["HARNESS_HOME"])
        and address_file().resolve() == here / "harness" / "host" / "host.json"
    ):
        raise ValueError("dedicated home required")
    row = _address(address_file())
    running = None
    if row:
        host = Host(row["url"], row["token"], pid=row["pid"])
        host.timeout = 4
        try:
            state = host.info()
        except OSError:
            state = None
        if state is not None:
            if state.get("pid") != row["pid"] or state.get("url") != row["url"]:
                raise ValueError("host changed")
            running = host
    if action == "status":
        if running is None:
            print("stopped")
        else:
            print(
                json.dumps(
                    {"pid": row["pid"], "idle_limit": state["idle_limit"], "open": state["open"]}
                )
            )
        return 0
    if action == "serve":
        from harness.host import http
        from harness.host.server import HostServer
        from harness_agent.memory.learning import Learning
        from harness_agent.runtime.life import Service

        # Requests for the initial HTML, scripts and API data arrive together.
        # Keep any larger platform default. This changes only the loopback UI.
        HostServer.request_queue_size = max(128, HostServer.request_queue_size)
        http.Handler._file = _operator_assets(http.Handler, http.statics()["app"])
        Learning.diff = _skill_diff
        Service.keep_alive = _has_work
        onboarding.offered = _catalog(onboarding, model_list)
        return _serve(serve, running, idle)
    if not running:
        raise ValueError("not running")
    if action == "open":
        import webbrowser

        if not webbrowser.open(running.page(), new=0):
            raise ValueError("browser unavailable")
    elif action == "stop":
        running.stop(force=False)
    else:
        raise ValueError("invalid action")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1], int(sys.argv[2])))
    except (OSError, ValueError, TypeError, RuntimeError, KeyError):
        print("管理画面の起動状態、使用中の会話、専用ホームを確認してください。", file=sys.stderr)
        raise SystemExit(1) from None
