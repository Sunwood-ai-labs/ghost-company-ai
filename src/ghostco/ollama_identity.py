"""Check a tagged model against an explicitly configured loopback Ollama server."""

import asyncio
import ipaddress
import json
import os
import re

import httpx

_PART = r"[A-Za-z0-9][A-Za-z0-9._-]*"
_NAME = re.compile(rf"{_PART}:{_PART}")
_ORIGIN = re.compile(r"http://(127(?:\.[0-9]{1,3}){3}):([1-9][0-9]{0,4})")
_LIMIT = 1024 * 1024


def valid(name: str) -> bool:
    return (
        isinstance(name, str)
        and len(name) <= 96
        and ".." not in name
        and "cloud" not in name.lower()
        and _NAME.fullmatch(name) is not None
    )


def origin(value: str | None = None) -> str:
    if value is None:
        value = os.getenv("GHOSTCO_OPENCODE_OLLAMA", "")
    match = _ORIGIN.fullmatch(value)
    if match and int(match[2]) <= 65535:
        try:
            if ipaddress.IPv4Address(match[1]).is_loopback:
                return value
        except ipaddress.AddressValueError:
            pass
    raise ValueError("Invalid local Ollama origin")


async def _tags(base: str) -> list:
    async with (
        asyncio.timeout(5),
        httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=3.0) as client,
        client.stream(
            "GET", base + "/api/tags", headers={"Accept-Encoding": "identity"}
        ) as response,
    ):
        if (
            response.status_code != 200
            or response.headers.get("content-encoding", "identity") != "identity"
        ):
            raise ValueError
        body = bytearray()
        async for chunk in response.aiter_bytes():
            if len(body) + len(chunk) > _LIMIT:
                raise ValueError
            body.extend(chunk)
    data = json.loads(body)
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        raise TypeError
    return data["models"]


async def fingerprint(name: str, *, base: str | None = None) -> str:
    if not valid(name):
        raise ValueError("Invalid local Ollama model name")
    base = origin(base)
    try:
        models = await _tags(base)
        if not all(isinstance(row, dict) for row in models):
            raise ValueError
        (model,) = (row for row in models if row.get("name") == name)
        digest = model.get("digest")
        size = model.get("size")
        if (
            "remote_host" not in model
            and "remote_model" not in model
            and type(size) is int
            and size > 0
            and isinstance(digest, str)
            and re.fullmatch(r"[0-9a-f]{64}", digest)
        ):
            return digest
    except (httpx.HTTPError, OSError, TypeError, ValueError, RecursionError):
        pass
    raise ValueError("Cannot verify local Ollama model")
