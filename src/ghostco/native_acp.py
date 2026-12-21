"""An opt-in ACP round trip in a new, disposable operator home."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Event


def settings(folder: Path, model: str, origin: str) -> dict[str, str]:
    from . import opencode

    env = opencode.environment(
        folder,
        "opencode-local/" + model,
        properties={"answer": {"type": "string"}},
        local_origin=origin,
    )
    config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    config["default_agent"] = "ghostco"
    config["agent"].update(title={"disable": True}, summary={"disable": True})
    config["compaction"] = {"auto": False}
    env["OPENCODE_CONFIG_CONTENT"] = json.dumps(config, separators=(",", ":"))
    return env


def selected(client, model: str) -> None:
    def values(category):
        return [x["currentValue"] for x in client.options if x.get("category") == category]

    if (
        not client.ready
        or not client.external_id
        or client.active is not None
        or values("model") != ["ghostco-local/" + model]
        or values("mode") != ["ghostco"]
    ):
        raise ValueError("wrong ACP session")


def receipt(events: list[dict], value: str) -> None:
    relevant = []
    for row in events:
        kind = row["event"]
        if kind in {"span_start", "action_refused", "permission", "error"}:
            raise ValueError("unexpected operation")
        if kind in {"agent_message", "external_turn_end"}:
            relevant.append(row)
    if (
        [x["event"] for x in relevant] != ["agent_message", "external_turn_end"]
        or relevant[1].get("stop_reason") != "end_turn"
        or json.loads(relevant[0]["text"]) != {"answer": value}
    ):
        raise ValueError("invalid ACP response")


def _roundtrip(executable: str, model: str, env: dict) -> None:
    from harness_external_agents.acp import AcpSession

    base = Path.cwd()
    if not (
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and base.name.startswith("ghost-acp-")
        and Path(os.environ["HOME"]) == base
        and Path(os.environ["HARNESS_DATA"]) == base / "harness"
    ):
        raise ValueError
    project = base / "project"
    project.mkdir()
    client = AcpSession(
        base / "run", "acp:opencode", project, [executable, "acp", "--pure"], environment=env
    )
    completed = Event()
    refused = Event()
    notify = client.state

    def observe(status, reason, **detail):
        notify(status, reason, **detail)
        if client.turn and (status == "IDLE" or client.ended):
            completed.set()

    def deny(name, args):
        refused.set()
        return {"end": "refused", "reason": "Connection check only"}

    client.state = observe
    client.action_guard = deny
    try:
        client.open("", ())
        selected(client, model)
        value = "MAPLE-" + secrets.token_hex(4)
        client.send_message('Reply with just this JSON object: {"answer":"' + value + '"}')
        if not completed.wait(75) or refused.is_set():
            raise ValueError("turn failed")
        with client.lock:
            selected(client, model)
            trace = client.directory / "events.jsonl"
            if trace.stat().st_size > 1_048_576:
                raise ValueError("oversized trace")
            receipt([json.loads(s) for s in trace.read_text(encoding="utf-8").splitlines()], value)
    finally:
        peer = client.peer
        if peer is not None:
            try:
                peer.process.stdin.close()
                peer.process.wait(timeout=4)
            except (OSError, subprocess.TimeoutExpired):
                pass
        client.close()
    if not peer or peer.process.returncode != 0:
        raise ValueError("ACP did not close cleanly")


def check(root: Path, model: str, origin: str) -> None:
    from . import native, ollama_identity, opencode
    from .host import _ProcessGroup

    def fingerprint():
        try:
            return asyncio.run(ollama_identity.fingerprint(model, base=origin))
        except (ValueError, OSError):
            raise ValueError(
                "この PC の Ollama の接続先と、導入済みのモデル名・タグを確認してください。"
            ) from None

    before = fingerprint()
    try:
        executable = opencode._binary()
    except (ValueError, OSError):
        raise ValueError(
            "OpenCode が見つかりません。GHOSTCO_OPENCODE_BIN に実行ファイルの絶対パスを指定してください。"
        ) from None
    with tempfile.TemporaryDirectory(prefix="ghost-acp-") as temp:
        folder = Path(temp).resolve()
        env = native.environment(folder)
        peer = settings(folder / "client", model, origin)
        env["PATH"] = peer["PATH"]
        options = (
            {"creationflags": subprocess.CREATE_NO_WINDOW}
            if os.name == "nt"
            else {"start_new_session": True}
        )
        with subprocess.Popen(
            native.command(root, str(executable), model, script=Path(__file__)),
            cwd=folder,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            **options,
        ) as child:
            group = None
            try:
                group = _ProcessGroup(child.pid)
                out, _ = child.communicate(json.dumps(peer).encode(), timeout=149)
            finally:
                if group:
                    try:
                        if os.name == "nt" or child.poll() is None:
                            group.kill()
                    finally:
                        group.close()
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)
            if child.returncode or out.strip() != b"ok":
                raise ValueError("OpenCode の ACP 接続とローカルモデルの応答を確認できません。")
    if before != fingerprint():
        raise ValueError("接続試験中にモデルの情報が変わりました。")


if __name__ == "__main__":
    try:
        _roundtrip(sys.argv[1], sys.argv[2], json.load(sys.stdin))
    except Exception:  # noqa: BLE001 - ACP diagnostics may include local paths or prompts.
        raise SystemExit(1) from None
    print("ok")
