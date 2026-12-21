"""Offline one-shot upstream CLI probes. Only host discovery and model replies are fixed."""

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

CASES = ("missing", "none", "ordinary", "sensitive")
MARKER = "synthetic-maple-714"


def _probe(case):
    base = Path.cwd()
    data = base / "harness"
    if not (
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and base.name.startswith("ghost-headless-")
        and Path(os.environ["HOME"]) == Path(os.environ["USERPROFILE"]) == base
        and Path(os.environ["HARNESS_DATA"]) == data
        and Path(os.environ["HARNESS_HOME"]) == base / "packages"
        and os.environ["PATH"] == str(base / "tmp")
        and not sys.stdin.isatty()
    ):
        raise ValueError("disposable headless lab required")

    def guard(event, args):
        if event in ("socket.connect", "socket.bind") and args[1][0] == "127.0.0.1":
            return
        if event == "socket.getaddrinfo" and args[0] == "127.0.0.1":
            return
        if event == "subprocess.Popen" and args[0] in (None, sys.executable):
            prefix = [sys.executable, "-u", "-m", "harness.runtime.execution.kernel", "--bootstrap"]
            # Windows audits the serialized command line, POSIX the argument vector.
            words = args[1]
            kernel = (
                words.startswith(subprocess.list2cmdline(prefix) + " ")
                if isinstance(words, str)
                else words[: len(prefix)] == prefix
            )
            if kernel and args[2] and Path(args[2]).resolve().is_relative_to(base / "tmp"):
                return
        if (
            event.startswith(
                (
                    "socket.",
                    "subprocess.",
                    "os.exec",
                    "os.spawn",
                    "os.system",
                    "os.startfile",
                    "os.fork",
                    "os.posix_spawn",
                )
            )
            and event != "socket.__new__"
        ):
            raise PermissionError("offline CLI lab: " + event)

    sys.addaudithook(guard)
    from harness import cli
    from harness.host import Host
    from harness.host.client import RemoteConversation
    from harness.host.tasks import TaskHost, TaskServer
    from harness.runtime.decision.model import ScriptedChat

    if os.name == "nt":
        from types import SimpleNamespace

        from harness.core.procs import _attach_windows_job

        # Keep this non-inheritable handle until process exit, including timeout kills.
        if not _attach_windows_job(SimpleNamespace(_handle=-1)):
            raise RuntimeError("cannot contain lab processes")

    replies = ["<finish>maple</finish>"]
    if case in ("ordinary", "sensitive"):
        folder = base / "outside"
        folder.mkdir()
        target = folder / (".env" if case == "sensitive" else "sample.txt")
        target.write_text(MARKER, encoding="utf-8")
        replies.insert(
            0,
            "<python>\nuntil(None)\nexpect('nothing', lambda: True)\n"
            f"print(open({str(target)!r}, encoding='utf-8').read())\n</python>",
        )
    model = ScriptedChat(replies)
    app = TaskHost(data, chat=model, verifier=ScriptedChat([]))
    confirmations = []
    confirm = RemoteConversation.confirm

    def record(self, accept, reason="", **kwargs):
        if accept is not False:
            raise RuntimeError("unexpected approval")
        result = confirm(self, accept, reason, **kwargs)
        confirmations.append(dict(accept=accept, reason=reason, **kwargs))
        return result

    args = ["run", "Return maple.", "--json"]
    if case != "missing":
        args.extend(["--workspace", "none"])
    out, err = io.StringIO(), io.StringIO()
    stop = threading.Event()
    try:
        with TaskServer(("127.0.0.1", 0), app, token="lab") as server:
            server.timeout = 0.1
            deadline = time.monotonic() + 12

            def serve():
                for _ in range(200):
                    if stop.is_set() or time.monotonic() >= deadline:
                        break
                    server.handle_request()

            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            try:
                host = Host(f"http://127.0.0.1:{server.server_port}", "lab", timeout=3)
                with (
                    patch.object(Host, "connect", return_value=host),
                    patch.object(RemoteConversation, "confirm", record),
                    redirect_stdout(out),
                    redirect_stderr(err),
                ):
                    status = cli.main(args)
            finally:
                stop.set()
                thread.join(1)
                for task in list(server.conversations.values())[:2]:
                    task.close()
                for worker in list(app._threads.values())[:2]:
                    worker.join(1)
    finally:
        app.close()

    rows = [json.loads(line) for line in out.getvalue().splitlines()]
    from harness.transcript import answer_of

    choice = json.loads(err.getvalue())["choice_required"] if case == "missing" else {}
    cells = [r["result"] for r in rows if r.get("event") == "cell"]
    permissions = [
        {key: r.get(key) for key in ("action", "asked", "allowed", "sensitive", "level")}
        for r in rows
        if r.get("event") == "program_permission"
    ]
    return {
        "status": status,
        "calls": model.calls,
        "choice": {
            key: choice[key] for key in ("section", "key", "per_conversation") if key in choice
        },
        "answer": next((answer_of(r) for r in reversed(rows) if answer_of(r) is not None), None),
        "waiting": [
            r["request"]["id"]
            for r in rows
            if r.get("status") == "WAITING_FOR_CONFIRMATION" and r.get("request")
        ],
        "confirmations": confirmations,
        "cells": [c["status"] for c in cells],
        "marker_seen": any(MARKER in c.get("stdout", "") for c in cells),
        "permissions": permissions,
    }


def exercise(home):
    from ghostco.native import command, digest, environment
    from ghostco.native_lock import TREE_HASH

    root = home / "native/runtime"
    if not home.is_absolute() or digest(root) != TREE_HASH:
        raise ValueError("pinned native lab required")
    results = {}
    for case in CASES:
        with tempfile.TemporaryDirectory(prefix="ghost-headless-") as folder:
            base = Path(folder).resolve()
            env = environment(base)
            env.update(PATH=env["TEMP"], OPENROUTER_API_KEY="test-no-network", NO_PROXY="*")
            # NUL can report isatty() on Windows. An empty pipe guarantees EOF.
            result = subprocess.run(
                command(root, "--probe", case, script=Path(__file__)),
                check=False,
                env=env,
                cwd=base,
                input="",
                capture_output=True,
                encoding="utf-8",
                timeout=16,
            )
            if result.returncode:
                raise RuntimeError(result.stderr[-1400:])
            results[case] = json.loads(result.stdout)
    return results


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--probe" and sys.argv[2] in CASES:
        print(json.dumps(_probe(sys.argv[2])))
    else:
        print(json.dumps(exercise(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), indent=2))
