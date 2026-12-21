"""Exercise the upstream dialogue CLI and SDK against a fixed loopback responder."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import TCPServer
from unittest.mock import patch

from ghostco import cli, native

# A new interpreter per step. Reuse the same identity and session in another
# profile and switch back to check both directions, including system context.
STEPS = (
    ("ghost", "maple", "desk"),
    ("Ghost", "maple", "desk"),
    ("agent", "maple", "desk"),
    ("Agent", "maple", "side"),
    ("ghost", "cedar", "desk"),
    ("Agent", "maple", "desk"),
    ("legacy", "maple", "desk"),
    ("ghost", "maple", "desk"),
    ("Agent", "maple", "desk"),
    ("ghost", "maple", "desk"),
)
PROFILES = ("",) * 7 + ("sales", "sales", "")
SDK = """
import json, sys
from harness.sdk import Ghost, Agent
alias, identity, session, prompt = sys.argv[1:]
bot = {"Ghost": Ghost, "Agent": Agent}[alias](identity)
print(json.dumps(bot.say(prompt, session=session)))
"""
GUARD = """
import sys
def guard(event, args):
    if event == "socket.connect" and args[1] == ("127.0.0.1", PORT):
        return
    if event == "socket.getaddrinfo" and args[:2] == ("127.0.0.1", PORT):
        return
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.system",
                         "os.startfile", "os.fork", "os.posix_spawn")) and event != "socket.__new__":
        raise PermissionError("offline say lab: " + event)
sys.addaudithook(guard)
"""


class LocalModel(HTTPServer):
    # HTTPServer normally performs a reverse DNS lookup when binding.
    server_bind = TCPServer.server_bind


class Reply(BaseHTTPRequestHandler):
    timeout = 3

    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        index = len(self.server.calls)
        if (
            self.path != "/v1/chat/completions"
            or payload["model"] != "say-lab"
            or payload.get("stream")
            or index >= len(STEPS)
        ):
            self.send_error(400)
            return
        self.server.calls.append(payload["messages"])
        message = {"role": "assistant", "content": f"reply-ZK{index}"}
        body = json.dumps(
            {
                "model": "say-lab",
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def exercise():
    source = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    with tempfile.TemporaryDirectory(prefix="ghost-say-") as folder:
        tmp = Path(folder).resolve()
        home = tmp / "company"
        home.mkdir(mode=0o700)
        (home / "native").mkdir(mode=0o700)
        shutil.copytree(source, home / "native/runtime")
        script = tmp / "say.py"
        script.write_text(SDK, encoding="utf-8")
        env = native.environment(tmp / "desktop")
        env.update(GHOSTCO_HOME=str(home), PATH=env["TEMP"])
        with LocalModel(("127.0.0.1", 0), Reply) as server:
            server.calls = []
            port = server.server_address[1]
            guard = GUARD.replace("PORT", str(port))
            worker = threading.Thread(target=server.serve_forever, args=(0.05,))
            worker.start()
            try:
                with (
                    patch.dict(os.environ, env, clear=True),
                    patch.object(native, "_RUN", guard + native._RUN),
                    patch.object(native, "_SCRIPT", guard + native._SCRIPT),
                ):
                    return dialogue(home, script, port, server.calls)
            finally:
                server.shutdown()
                worker.join(timeout=2)


def dialogue(home, script, port, calls):
    profiles = {
        "": home / "native/operator/harness",
        "sales": home / "native/operator-sales/harness",
    }
    profile = ""
    deadline = time.monotonic() + 100
    execute = subprocess.run

    def run(*args, legacy=False):
        prefix = ["--profile", profile] if profile else []
        results = []

        def bounded(command, **kwargs):
            kwargs.update(
                timeout=min(12, deadline - time.monotonic()),
                capture_output=True,
                stdin=subprocess.DEVNULL,
                encoding="utf-8",
            )
            result = execute(command, **kwargs)
            results.append(result)
            return result

        with (
            patch.object(sys, "argv", ["ghostco", "native", *prefix, *args]),
            patch.object(subprocess, "run", bounded),
        ):
            status = cli.main()
        if (
            any((data / "host/host.json").exists() for data in profiles.values())
            or len(results) != 1
        ):
            raise RuntimeError("unexpected launch")
        result = results[0]
        if status:
            raise RuntimeError(result.stderr[-1200:])
        if legacy != ("earlier form" in result.stderr):
            raise RuntimeError("unexpected legacy syntax")
        return json.loads(result.stdout)

    for name in ("maple", "cedar"):
        run("run", "ghost", "--json", "new", name, "--name", name.title())
    model = {
        "model": "say-lab",
        "provider": "ollama",
        "stream": False,
        "base_url": f"http://127.0.0.1:{port}/v1",
    }
    profile = "sales"
    run("run", "ghost", "--json", "new", "maple", "--name", "Sales Maple")
    for data in profiles.values():
        (data / "models.json").write_text(json.dumps([model]), encoding="utf-8")
    prior = []
    shared = {}
    for i, (alias, identity, session) in enumerate(STEPS):
        profile = PROFILES[i]
        prompt = f"prompt-QV{i}"
        if alias in ("Ghost", "Agent"):
            result = run("script", str(script), alias, identity, session, prompt)
        elif alias == "legacy":
            result = run(
                "run",
                "ghost",
                "--json",
                "--identity",
                identity,
                prompt,
                "--session",
                session,
                legacy=True,
            )
        else:
            result = run(
                "run", alias, "--json", "--identity", identity, "say", "--session", session, prompt
            )
        expected = {"identity": identity, "session": session, "answer": f"reply-ZK{i}"}
        if result != expected or len(calls) != i + 1:
            raise RuntimeError(f"step {i}: {result!r}, {len(calls)} calls")
        count, other = check_history(i, calls[i])
        prior.append(count)
        if other:
            shared[i] = other
    return {
        "turns": len(calls),
        "sdk": sum(a in ("Ghost", "Agent") for a, _, _ in STEPS),
        "legacy": sum(a == "legacy" for a, _, _ in STEPS),
        "prior_turns": prior,
        "cross_session_system": shared,
    }


def check_history(i, messages):
    expected = []
    for j in range(i):
        if PROFILES[j] == PROFILES[i] and STEPS[j][1:] == STEPS[i][1:]:
            expected.extend([("user", f"prompt-QV{j}"), ("assistant", f"reply-ZK{j}")])
    expected.append(("user", f"prompt-QV{i}"))
    actual = [
        (message["role"], token)
        for message in messages
        for token in re.findall(r"(?:prompt-QV|reply-ZK)\d+", json.dumps(message))
    ]
    # Upstream also projects same-owner experience into the system prompt.
    # Keep this distinct from dialogue history, and never exempt another identity.
    shared = []
    for role, token in actual:
        if role != "system":
            continue
        origin = int(re.search(r"\d+$", token).group())
        if (
            origin >= i
            or PROFILES[origin] != PROFILES[i]
            or STEPS[origin][1] != STEPS[i][1]
            or STEPS[origin][2] == STEPS[i][2]
        ):
            raise RuntimeError(f"unexpected system context at {i}: {token}")
        shared.append(token)
    if shared and not any(
        m["role"] == "system" and "Continuous experience across your other settings" in str(m)
        for m in messages
    ):
        raise RuntimeError(f"unidentified system context at {i}")
    actual = [(role, token) for role, token in actual if role != "system"]
    if actual != expected:
        raise RuntimeError(f"step {i}: {actual} != {expected}")
    return len(actual) // 2, shared


if __name__ == "__main__":
    print(json.dumps(exercise()))
