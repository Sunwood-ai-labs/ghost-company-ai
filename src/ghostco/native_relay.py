"""One bounded upstream Session per turn. Only the receiver owns model credentials."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
from contextlib import asynccontextmanager
from dataclasses import astuple
from pathlib import Path

from . import native, native_notes
from .config import _path
from .harnesses import ROLES
from .model import ModelError

MAX_TEXT = 4000
ERROR = "純正 Bot の会話を確認できません。運用PCで ghostco native check を実行してください。"


def fingerprint(router, role: str, routes) -> str:
    """Never replay stored text to an endpoint selected after a restart."""
    agent = routes.client(role) if routes else router.model
    config = getattr(agent, "config", None)
    target = getattr(agent, "target", "")
    source = [
        role,
        target,
        getattr(config, "model", ""),
        getattr(config, "base_url", ""),
        getattr(config, "key_env", ""),
        os.environ.get("GHOSTCO_OPENCODE_OLLAMA", "")
        if target.startswith("opencode-local/")
        else "",
    ]
    if not (source[1] or source[2]) or role not in ROLES:
        raise ValueError("missing route")
    return hashlib.sha256(json.dumps(source).encode()).hexdigest()


def location(home, scope, role):
    topic = hashlib.sha256(json.dumps([*astuple(scope), role]).encode()).hexdigest()
    return _path(home / "native" / "private" / topic)


async def _send(pipe, value):
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    if len(data) > 65535:
        raise ModelError("質問を短くして、もう一度送ってください。")
    pipe.write(data + b"\n")
    await pipe.drain()


async def _read(pipe, key):
    data = await pipe.readline()
    if not data.endswith(b"\n") or len(data) > 192 * 1024:
        raise ModelError(ERROR)
    frame = json.loads(data)
    if not isinstance(frame, dict) or set(frame) != {key}:
        raise ModelError(ERROR)
    return frame[key]


def _messages(history, text):
    if not isinstance(history, list) or len(history) > 15:
        raise ModelError(ERROR)
    result = []
    size = 0
    for pair in history:
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or not all(isinstance(v, str) and 0 < len(v) <= MAX_TEXT for v in pair)
        ):
            raise ModelError(ERROR)
        size += len(pair[0]) + len(pair[1])
        if size > 12000:
            raise ModelError(ERROR)
        result.extend(
            [
                {"role": "user", "content": pair[0]},
                {
                    "role": "assistant",
                    "content": json.dumps({"summary": pair[1]}, ensure_ascii=False),
                },
            ]
        )
    return [*result, {"role": "user", "content": text}]


@asynccontextmanager
async def _process(home, scope, role):
    if role not in ROLES:
        raise ModelError(ERROR)
    try:
        root = await asyncio.to_thread(native.checked, home)
        folder = location(home, scope, role)
        # The pinned runtime appends session directories and an atomic-write suffix.
        # Use the same extended local path for cwd and HOME after validating the path.
        if sys.platform == "win32" and len(folder.drive) == 2 and folder.drive.endswith(":"):
            folder = Path("\\\\?\\" + str(folder))
        env = native.environment(folder)
        env["PATH"] = env["TEMP"]
        script = Path(__file__).with_name("native_turn.py")
        options = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        proc = await asyncio.create_subprocess_exec(
            *native.command(root, script=script),
            cwd=folder,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=196608,
            **options,
        )
    except (OSError, ValueError) as exc:
        raise ModelError(ERROR) from exc
    try:
        yield proc
    except (OSError, ValueError) as exc:
        raise ModelError(ERROR) from exc
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await asyncio.wait_for(proc.wait(), timeout=5)


async def turn(home, scope, role, text, reply):
    if not 0 < len(text) <= MAX_TEXT:
        raise ModelError(ERROR)
    async with _process(home, scope, role) as proc:
        async with asyncio.timeout(20):
            await _send(proc.stdin, {"role": role, "text": text})
            messages = _messages(await _read(proc.stdout, "history"), text)
        # Only the requested question and successful prior pairs reach the selected model.
        answer = await reply(messages)
        async with asyncio.timeout(20):
            await _send(proc.stdin, answer)
            proc.stdin.close()
            actual = await _read(proc.stdout, "answer")
            if actual != answer or await proc.wait() != 0 or await proc.stdout.read(1):
                raise ModelError(ERROR)
        return actual


async def _note_request(home, scope, role, text):
    native_notes.parse(text)
    async with _process(home, scope, role) as proc, asyncio.timeout(20):
        await _send(proc.stdin, {"role": role, "note": text})
        proc.stdin.close()
        message = await _read(proc.stdout, "note")
        if await proc.wait() != 0 or await proc.stdout.read(1):
            raise ModelError(ERROR)
        return message


async def note(home, scope, role, text):
    return native_notes.receipt(text, await _note_request(home, scope, role, text))


async def note_value(home, scope, role, key):
    """Read one explicit private note. Never parse a localized message as data."""
    text = f"!ghost recall {key}"
    raw = await _note_request(home, scope, role, text)
    if raw == "missing":
        return None
    return native_notes.checked_value(key, raw)
