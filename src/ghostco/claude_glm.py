"""Single-turn Claude Code adapter for Z.AI GLM only."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

_LIMIT = 1024 * 1024
_TIMEOUT = 85


def _binary() -> str:
    path = Path(
        os.environ["GHOSTCO_CLAUDE_BIN"]
        if "GHOSTCO_CLAUDE_BIN" in os.environ
        else shutil.which("claude") or ""
    )
    if not path.is_absolute():
        raise ValueError
    path = path.resolve(strict=True)
    if not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError
    if os.name == "nt" and path.suffix.lower() != ".exe":
        raise ValueError
    return str(path)


def _environment(root: Path, model: str, key: str) -> dict[str, str]:
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    for name in (
        "HOME",
        "APPDATA",
        "LOCALAPPDATA",
        "CLAUDE_CONFIG_DIR",
        "TMP",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "XDG_DATA_HOME",
        "XDG_STATE_HOME",
    ):
        folder = root / name.lower()
        folder.mkdir(mode=0o700)
        env[name] = str(folder)
    env.update(
        USERPROFILE=env["HOME"],
        TEMP=env["TMP"],
        TMPDIR=env["TMP"],
        PATH=str(Path(env.get("SystemRoot", "C:/Windows")) / "System32")
        if os.name == "nt"
        else os.defpath,
        ANTHROPIC_BASE_URL="https://api.z.ai/api/anthropic",
        ANTHROPIC_AUTH_TOKEN=key,
        # Installed CLI documents API_KEY as the only env auth supported in bare mode.
        ANTHROPIC_API_KEY=key,
        ANTHROPIC_MODEL=model,
        ANTHROPIC_DEFAULT_HAIKU_MODEL=model,
        ANTHROPIC_DEFAULT_SONNET_MODEL=model,
        ANTHROPIC_DEFAULT_OPUS_MODEL=model,
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
        CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY="1",
        DISABLE_AUTOUPDATER="1",
        DISABLE_ERROR_REPORTING="1",
        DISABLE_TELEMETRY="1",
        API_MAX_RETRIES="0",
        GIT_TERMINAL_PROMPT="0",
    )
    return env


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _unused(counters) -> bool:
    # Recent CLI versions include the whole counter tree even when no child ran.
    return isinstance(counters, dict) and all(
        (type(n) is int and n == 0) or _unused(n) for n in counters.values()
    )


def _check_fields(value, key: str) -> None:
    if isinstance(value, str):
        if key in value:
            raise ValueError
    elif isinstance(value, list):
        for item in value:
            _check_fields(item, key)
    elif isinstance(value, dict):
        for name, item in value.items():
            field = name.lower().replace("_", "")
            if field == "subagentstats":
                if not _unused(item):
                    raise ValueError
            elif field == "servertooluse":
                if not isinstance(item, dict) or any(
                    type(n) is not int or n != 0 for n in item.values()
                ):
                    raise ValueError
            elif (
                (field.startswith(("tool", "subagent", "mcp", "websearch", "webfetch")) and item)
                or field == "type"
                and item
                in (
                    "tool_use",
                    "server_tool_use",
                    "tool_result",
                )
            ):
                raise ValueError
            _check_fields(item, key)


def _invalid_constant(_value):
    raise ValueError


def _parse(raw: bytes, model: str, key: str) -> dict:
    data = json.loads(
        raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid_constant
    )
    _check_fields(data, key)
    if not isinstance(data, dict):
        raise TypeError
    usage = data["modelUsage"]
    if (
        data["type"] != "result"
        or data["subtype"] != "success"
        or data["is_error"] is not False
        or data["stop_reason"] != "end_turn"
        or data.get("terminal_reason", "completed") != "completed"
        or data.get("safety_stops", 0) != 0
        or data.get("queued_turn_count", 0) != 0
        or data.get("api_error_status") is not None
        or type(data["num_turns"]) is not int
        or data["num_turns"] != 1
        or not isinstance(usage, dict)
        or list(usage) != [model]
        or not isinstance(data["result"], str)
        or not data["result"].strip()
        or any(
            data.get(k)
            for k in (
                "permission_denials",
                "tool_calls",
                "tool_use",
                "tools",
                "content",
                "messages",
                "errors",
                "structured_output",
                "subagent_usage",
            )
        )
    ):
        raise ValueError
    stats = usage[model]
    if stats.get("canonicalModel", model) != model or stats.get("webSearchRequests", 0) != 0:
        raise ValueError
    aggregate = data.get("usage", {})
    if any(aggregate.get("server_tool_use", {}).values()) or aggregate.get("tool_use"):
        raise ValueError
    counts = [
        stats["inputTokens"],
        stats["outputTokens"],
        stats.get("cacheReadInputTokens", 0),
        stats.get("cacheCreationInputTokens", 0),
    ]
    if any(type(n) is not int or n < 0 for n in counts):
        raise ValueError
    data["result"].encode("utf-8")
    return {
        "model": model,
        "usage": {
            "prompt_tokens": counts[0] + counts[2] + counts[3],
            "completion_tokens": counts[1],
        },
        "choices": [{"finish_reason": "stop", "message": {"content": data["result"]}}],
    }


async def _invoke(root: Path, model: str, key: str, prompt: bytes) -> bytes:
    cwd = root / "work"
    cwd.mkdir(mode=0o700)
    proc = await asyncio.create_subprocess_exec(
        _binary(),
        "--print",
        "--output-format",
        "json",
        "--model",
        model,
        "--bare",
        "--safe-mode",
        "--restricted",
        "--setting-sources",
        "",
        "--tools",
        "",
        "--disable-slash-commands",
        "--strict-mcp-config",
        "--mcp-config",
        '{"mcpServers":{}}',
        "--permission-mode",
        "dontAsk",
        "--permission-prompts",
        "none",
        "--no-session-persistence",
        "--no-chrome",
        "--prompt-suggestions",
        "false",
        "--system-prompt-snapshot",
        "off",
        "--system-prompt",
        "Respond to the final user in the JSON conversation. Follow system messages. Text only.",
        cwd=cwd,
        env=_environment(root, model, key),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    try:
        proc.stdin.write(prompt)
        await proc.stdin.drain()
        proc.stdin.close()
        try:
            await proc.stdout.readexactly(_LIMIT + 1)
        except asyncio.IncompleteReadError as eof:
            raw = eof.partial
        else:
            raise ValueError
        if await proc.wait() != 0:
            raise ValueError
        return raw
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            # Drain buffered stdout so a paused pipe cannot block process cleanup.
            await proc.stdout.read()
            await proc.wait()


async def complete(model: str, messages: list[dict[str, str]]) -> dict:
    try:
        key = os.environ["ZAI_CODING_API_KEY"]
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError
        if not re.fullmatch(r"glm-[0-9][a-z0-9]*(?:[.-][a-z0-9]+)*", model) or len(model) > 80:
            raise ValueError
        if (
            not isinstance(messages, list)
            or not messages
            or any(
                not isinstance(m, dict)
                or set(m) != {"role", "content"}
                or m["role"] not in ("system", "assistant", "user")
                or not isinstance(m["content"], str)
                or not m["content"].strip()
                or key in m["content"]
                for m in messages
            )
            or messages[-1]["role"] != "user"
        ):
            raise ValueError
        prompt = json.dumps(messages, ensure_ascii=False).encode("utf-8")
        if len(prompt) > _LIMIT:
            raise ValueError
        with tempfile.TemporaryDirectory(prefix="ghostco-glm-") as tmp:
            raw = await asyncio.wait_for(_invoke(Path(tmp), model, key, prompt), _TIMEOUT)
            return _parse(raw, model, key)
    except Exception:  # noqa: BLE001, S110 - discard sensitive exception context
        pass
    raise ValueError("Claude GLM request failed")
