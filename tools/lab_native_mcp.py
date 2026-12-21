"""Probe pinned MCP over stdio with a disposable TaskHost and scripted replies only."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

_BUDGET = {"max_model_calls": 2, "max_wall_seconds": 8}
_TASK = "Return the word maple."


def _serve():
    base = Path.cwd()
    if not (
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and base.name.startswith("ghost-mcp-")
        and Path(os.environ["HOME"]) == Path(os.environ["USERPROFILE"]) == base
        and Path(os.environ["HARNESS_DATA"]) == base / "harness"
        and Path(os.environ["HARNESS_HOME"]) == base / "packages"
        and os.environ["PATH"] == str(base / "tmp")
    ):
        raise ValueError("disposable native lab required")

    from harness.host import Host
    from harness.host.tasks import TaskHost, TaskServer
    from harness.runtime.decision.model import ScriptedChat
    from harness_mcp_server.server import McpServer, serve_stdio

    posts = []

    class RecordingClient(Host):
        def post(self, path, body, timeout=None):
            if path == "/api/tasks":
                posts.append(body)
            return super().post(path, body, timeout=3)

    model = ScriptedChat(["<finish>maple</finish>"], waits=False)
    app = TaskHost(base / "harness", chat=model, verifier=ScriptedChat([]))
    stop = threading.Event()
    try:
        with TaskServer(("127.0.0.1", 0), app, token="lab") as server:
            server.timeout = 0.1
            deadline = time.monotonic() + 14

            def respond():
                for _ in range(200):
                    if stop.is_set() or time.monotonic() >= deadline:
                        break
                    server.handle_request()

            thread = threading.Thread(target=respond, daemon=True)
            thread.start()
            try:
                host = RecordingClient(f"http://127.0.0.1:{server.server_port}", "lab", timeout=3)
                serve_stdio(McpServer(host=host), sys.stdin, sys.stdout)
            finally:
                stop.set()
                thread.join(1)
                for task in list(server.conversations.values())[:4]:
                    task.close()
                for worker in list(app._threads.values())[:4]:
                    worker.join(1)
    finally:
        app.close()
    (base / "report.json").write_text(
        json.dumps({"pid": os.getpid(), "posts": posts, "calls": model.calls})
    )


def _requests(chat):
    yield {
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "lab", "version": "1"},
        },
    }
    yield {"method": "notifications/initialized"}
    yield {"id": 2, "method": "tools/list"}
    valid = {"task": _TASK, "workspace": "none", "wait_seconds": 8, "budget": _BUDGET}
    if chat:
        valid["chat"] = "fictional-chat"
    cases = [
        valid,
        {**valid, "budget": 2},
        {**valid, "budget": "2"},
        {**valid, "budget": []},
        {**valid, "task": " "},
        {**valid, "workspace": 1},
    ]
    for index, args in enumerate(cases, 3):
        yield {
            "id": index,
            "method": "tools/call",
            "params": {
                "name": "run_task",
                "arguments": args,
            },
        }


def exercise(home):
    from ghostco.native import command, digest, environment
    from ghostco.native_lock import TREE_HASH

    root = home / "native" / "runtime"
    if not home.is_absolute() or digest(root) != TREE_HASH:
        raise ValueError("pinned native lab required")
    results = []
    for chat in (False, True):
        with tempfile.TemporaryDirectory(prefix="ghost-mcp-") as folder:
            base = Path(folder)
            env = environment(base)
            env.update(PATH=env["TEMP"], OPENROUTER_API_KEY="test-no-network", NO_PROXY="*")
            payload = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in _requests(chat))
            run = subprocess.run(
                command(root, "--stdio", script=Path(__file__)),
                check=False,
                cwd=base,
                env=env,
                input=payload,
                capture_output=True,
                encoding="utf-8",
                timeout=18,
            )
            if run.returncode:
                raise RuntimeError(run.stderr[-1500:])
            rows = [json.loads(line) for line in run.stdout.splitlines()]
            replies = {row["id"]: row["result"] for row in rows}
            if len(rows) != 8 or set(replies) != set(range(1, 9)):
                raise RuntimeError("unexpected MCP replies")
            tools = {t["name"]: t["inputSchema"] for t in replies[2]["tools"]}
            results.append(
                {
                    "chat_supplied": chat,
                    "server": replies[1]["serverInfo"],
                    "protocol": replies[1]["protocolVersion"],
                    "tools": list(tools),
                    "schema": tools["run_task"],
                    "result": replies[3],
                    "invalid": [replies[i] for i in range(4, 9)],
                    **json.loads((base / "report.json").read_text()),
                }
            )
    return results


if __name__ == "__main__":
    if sys.argv[1:] == ["--stdio"]:
        _serve()
    else:
        print(json.dumps(exercise(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])), indent=2))
