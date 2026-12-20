"""Exercise real OpenCode and Claude Code executables against disposable local fixtures."""

import argparse
import asyncio
import json
import os
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from aiohttp import web

from ghostco import claude_glm, harnesses, opencode
from ghostco.model import ModelError
from tools.acceptance import require

TEST = "ghostco-local-free"
GLM = "glm-5.4"
ANSWER = '{"summary":"SKYLIGHT"}'


def anthropic():
    header = {
        "id": "msg_synthetic_001",
        "type": "message",
        "role": "assistant",
        "model": GLM,
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 17, "output_tokens": 0},
    }
    events = [
        {"type": "message_start", "message": header},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": ANSWER},
        },
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn", "stop_sequence": None},
            "usage": {"output_tokens": 4},
        },
        {"type": "message_stop"},
    ]
    return "".join(f"event: {i['type']}\ndata: {json.dumps(i)}\n\n" for i in events)


def compatible():
    frame = {
        "id": "chatcmpl-local",
        "object": "chat.completion.chunk",
        "model": TEST,
        "created": 1000,
    }
    packets = [
        {
            **frame,
            "choices": [
                {
                    "index": 0,
                    "delta": {"role": "assistant", "content": ANSWER},
                    "finish_reason": None,
                }
            ],
        },
        {
            **frame,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 17, "completion_tokens": 4},
        },
    ]
    return "".join("data: " + json.dumps(s) + "\n\n" for s in packets) + "data: [DONE]\n\n"


def local_only(stack, origin):
    # Use a nonexistent catalog ID. This lab deliberately exercises the adapters
    # with a scripted loopback endpoint, never the operator's enrolled models.
    oc_env, glm_env = opencode.environment, claude_glm._environment

    def local_oc(root, model):
        env = oc_env(root, model)
        config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
        config["provider"] = {
            "opencode": {
                "npm": "@ai-sdk/openai-compatible",
                "options": {"baseURL": origin + "/v1", "apiKey": "synthetic"},
                "models": {
                    TEST: {
                        "name": "Test",
                        "limit": {"context": 64000, "output": 1024},
                        "cost": {"input": 0, "output": 0},
                    }
                },
            }
        }
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps(config)
        env["OPENCODE_DISABLE_MODELS_FETCH"] = "1"
        return env

    def local_glm(*args):
        env = glm_env(*args)
        env["ANTHROPIC_BASE_URL"] = origin
        return env

    stack.enter_context(patch.object(opencode, "environment", local_oc))
    stack.enter_context(patch.object(opencode, "_catalog", return_value=("opencode/" + TEST,)))
    stack.enter_context(patch.object(claude_glm, "_environment", local_glm))
    stack.enter_context(
        patch.dict(os.environ, {"ZAI_CODING_API_KEY": "test-key-used-on-localhost"})
    )


async def exercise(which):
    calls = []

    async def respond(request):
        data = await request.json()
        calls.append(data.get("model"))
        if (
            data.get("tools")
            or "SKYLIGHT" not in str(data.get("messages"))
            or not data.get("stream")
        ):
            raise web.HTTPBadRequest
        if data.get("model") == GLM and request.path == "/v1/messages":
            text = anthropic()
        elif data.get("model") == TEST and request.path == "/v1/chat/completions":
            if calls.count(TEST) == 2:
                return web.json_response(
                    {"error": {"type": "rate_limit_exceeded", "message": "rate limit exceeded"}},
                    status=429,
                    headers={"Retry-After": "60"},
                )
            text = compatible()
        else:
            raise web.HTTPBadRequest
        return web.Response(text=text, content_type="text/event-stream")

    app = web.Application()
    app.router.add_post("/v1/{path:.*}", respond)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        origin = "http://127.0.0.1:" + str(runner.addresses[0][1])
        with tempfile.TemporaryDirectory(prefix="ghostco-cli-lab-") as tmp, ExitStack() as stack:
            home = Path(tmp)
            local_only(stack, origin)
            spec = {
                "version": 1,
                "default": "lab",
                "instances": {"lab": "opencode/" + TEST, "coding": "claude-glm/" + GLM},
                "roles": {"dev": "coding"},
            }
            harnesses.install(home, spec)
            registry = harnesses.Registry.load(home)
            expected = []
            for kind, role, name in [("claude", "dev", GLM), ("opencode", "research", TEST)]:
                if which not in (kind, "both"):
                    continue
                employee = registry.client(role)
                request = [{"role": "user", "content": "Use the word SKYLIGHT in summary."}]
                result = await employee.propose(
                    "Return a single JSON answer.", request, report=True
                )
                expected.append(name)
                require(result.summary == "SKYLIGHT" and result.code is None and calls == expected)
                print(f"PASS {kind} role={role} provider=fixture requests=1 tools=0", flush=True)
                if kind == "opencode":
                    try:
                        await employee.propose("Test the rate limit.", request, report=True)
                    except ModelError as exc:
                        require("Provider limit reached" in str(exc))
                    else:
                        raise RuntimeError("OpenCode accepted throttled output")
                    expected.append(TEST)
                    require(calls == expected)
                    print("PASS OpenCode HTTP 429 stopped with one fixture request", flush=True)
    finally:
        await runner.cleanup()


async def exercise_local():
    tag = "glm-4.7-flash:q4_K_M"
    calls = []
    invalid = []

    async def tags(request):
        calls.append("tags")
        return web.json_response(
            {"models": [{"name": tag, "model": tag, "size": 1024, "digest": "a" * 64}]}
        )

    async def complete(request):
        calls.append("chat")
        data = await request.json()
        messages = data.get("messages") or []
        fmt = data.get("response_format") or {}
        schema = (fmt.get("json_schema") or {}).get("schema") or {}
        checks = {
            "model": data.get("model") == tag,
            "stream": data.get("stream") is True,
            "tools": not data.get("tools"),
            "last_role": bool(messages) and messages[-1].get("role") == "user",
            "prompt": "SKYLIGHT" in str(messages),
            "format": fmt.get("type") == "json_schema",
            "required": schema.get("required") == ["summary"],
            "temperature": type(data.get("temperature")) in (int, float)
            and data["temperature"] == 0,
        }
        invalid.extend(key for key, ok in checks.items() if not ok)
        if invalid:
            raise web.HTTPBadRequest
        # Cross a full server heartbeat before the first token. A quick reply
        # can hide clients that stall during local inference.
        await asyncio.sleep(16)
        return web.Response(text=compatible().replace(TEST, tag), content_type="text/event-stream")

    app = web.Application()
    app.router.add_get("/api/tags", tags, allow_head=False)
    app.router.add_post("/v1/chat/completions", complete)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", 0).start()
        origin = "http://127.0.0.1:" + str(runner.addresses[0][1])
        with (
            tempfile.TemporaryDirectory(prefix="ghostco-native-lab-") as tmp,
            patch.dict(os.environ, {"GHOSTCO_OPENCODE_OLLAMA": origin}),
        ):
            home = Path(tmp)
            spec = {
                "version": 1,
                "default": "lab",
                "instances": {"lab": "opencode-local/" + tag},
                "roles": {"dev": "lab"},
            }
            harnesses.install(home, spec)
            registry = harnesses.Registry.load(home)
            request = [{"role": "user", "content": "Use the word SKYLIGHT in summary."}]
            result = await registry.client("dev").propose(
                "Return a single JSON answer.", request, report=True
            )
            require(result.summary == "SKYLIGHT" and result.code is None)
            require(not invalid and calls == ["tags", "chat", "tags"])
            print("PASS local role=dev tags=2 requests=1 tools=0 last_role=user", flush=True)
    except (ModelError, ValueError, RuntimeError, OSError, AssertionError):
        reason = ",".join(invalid) or "route, request order or report"
        raise RuntimeError(f"OpenCode local fixture failed ({reason})") from None
    finally:
        await runner.cleanup()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", choices=["opencode", "claude", "both", "local"], required=True)
    which = parser.parse_args().runtime
    if which != "local":
        async with asyncio.timeout(55):
            await exercise(which)
    if which in ("local", "opencode", "both"):
        async with asyncio.timeout(55):
            await exercise_local()


if __name__ == "__main__":
    asyncio.run(main())
