"""Trace one deliberately requested OpenCode ACP check through a loopback Ollama."""

import argparse
import asyncio
import json
import os
import re
import time
from pathlib import Path

import httpx
from aiohttp import web

from ghostco import native, native_acp, ollama_identity

_PROMPT = re.compile(r'Reply with just this JSON object: \{"answer":"(MAPLE-[0-9a-f]{8})"\}')


def verify_request(data, model):
    last = data["messages"][-1]
    content = last["content"]
    if isinstance(content, list) and len(content) == 1 and content[0].get("type") == "text":
        content = content[0].get("text")
    match = _PROMPT.fullmatch(content) if isinstance(content, str) else None
    if (
        not match
        or data["model"] != model
        or last["role"] != "user"
        or data.get("stream") is not True
        or data.get("tools")
        or data.get("functions")
    ):
        raise ValueError("unexpected request")
    return match[1]


def verify_stream(body: bytes, model: str, challenge: str) -> dict:
    lines = [s[6:] for s in body.decode().splitlines() if s.startswith("data: ")]
    if not lines or lines.pop() != "[DONE]":
        raise ValueError("unfinished local stream")
    answer = []
    stops = []
    usage = []
    for line in lines:
        data = json.loads(line)
        if data.get("model") != model:
            raise ValueError("wrong Ollama model")
        for choice in data["choices"]:
            delta = choice["delta"]
            if delta.get("tool_calls") or delta.get("function_call") or choice["index"] != 0:
                raise ValueError("unexpected operation")
            answer.append(delta.get("content") or "")
            if choice.get("finish_reason"):
                stops.append(choice["finish_reason"])
        if data.get("usage"):
            usage.append([data["usage"][k] for k in ("prompt_tokens", "completion_tokens")])
    if (
        stops != ["stop"]
        or json.loads("".join(answer)) != {"answer": challenge}
        or len(usage) != 1
        or any(type(n) is not int or n <= 0 for n in usage[0])
    ):
        raise ValueError("unexpected local completion")
    return {"model": model, "input": usage[0][0], "output": usage[0][1], "tools": 0}


async def live(origin: str, model: str):
    base = ollama_identity.origin(origin)
    root = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    expected = [("GET", "/api/tags"), ("POST", "/v1/chat/completions"), ("GET", "/api/tags")]
    seen = []
    result = {}
    start = time.monotonic()
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=65) as http:

        async def handle(request):
            item = (request.method, request.path)
            seen.append(item)
            if seen != expected[: len(seen)] or request.query or request.headers.get("Origin"):
                raise web.HTTPForbidden()
            payload = {}
            if request.method == "POST":
                data = await request.json()
                challenge = verify_request(data, model)
                payload = {"json": data}
            async with http.stream(request.method, base + request.path, **payload) as response:
                if response.status_code != 200:
                    raise web.HTTPBadGateway()
                buf = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(buf) + len(chunk) > 1048576:
                        raise web.HTTPBadGateway()
                    buf.extend(chunk)
                if request.method == "POST":
                    result.update(verify_stream(bytes(buf), model, challenge))
                return web.Response(
                    body=bytes(buf), headers={"Content-Type": response.headers["content-type"]}
                )

        app = web.Application(client_max_size=262144)
        app.router.add_route("*", "/{path:.*}", handle)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            proxy = "http://127.0.0.1:" + str(runner.addresses[0][1])
            await asyncio.to_thread(native_acp.check, root, model, proxy)
        finally:
            await runner.cleanup()
    if seen != expected or not result:
        raise RuntimeError("incomplete ACP check")
    return dict(result, requests=seen, seconds=round(time.monotonic() - start, 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--live", required=True, action="store_true")
    parser.add_argument("--origin", default="http://127.0.0.1:11434")
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(live(args.origin, args.model))))
