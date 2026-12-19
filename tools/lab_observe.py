"""Ephemeral checks for the disposable Linux lab. Never persist chat payloads."""

import ctypes
import hashlib
import json
import os
import re
import sys
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass

import httpx
from aiohttp import web


@contextmanager
def observe_directory(workspace):
    """Check once just before approval, including create-and-delete between samples."""
    if sys.platform != "linux":
        raise RuntimeError("Linux required for directory event checks")
    libc = ctypes.CDLL(None, use_errno=True)
    handle = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if handle < 0:
        raise OSError("cannot initialize event observation")
    try:
        # MODIFY, ATTRIB, CLOSE_WRITE, MOVED_FROM/TO, CREATE, DELETE and self events.
        if libc.inotify_add_watch(handle, os.fsencode(workspace), 0xFCE) < 0:
            raise OSError("cannot observe the workspace")

        def confirm_empty():
            try:
                os.read(handle, 65536)
            except BlockingIOError:
                return
            raise ValueError("unexpected event before approval")

        yield confirm_empty
    finally:
        os.close(handle)


@dataclass
class ConversationCheck:
    first: bytes = b""
    included: bool = False
    calls: int = 0
    response: str = "not seen"

    def observe_response(self, response):
        self.response = "HTTP " + str(response.status_code)
        if not response.is_success:
            return
        try:
            message = response.json()["choices"][0]["message"]
            body = json.loads(message["content"])
            if not isinstance(body, dict):
                raise TypeError
            if "decision" in body:
                self.response = "review" if body["decision"] == "review" else "decline or invalid"
            elif "selection" in body:
                self.response = "receipt selection"
            elif body.get("answer_from") == "changes":
                self.response = "changes"
            else:
                self.response = "code" if body.get("code") is not None else "summary"
        except (TypeError, KeyError, ValueError, IndexError, RecursionError):
            self.response = "unrecognized response"

    def inspect(self, messages):
        if not messages or messages[-1]["role"] != "user":
            raise ValueError("missing owner input")
        users = [
            hashlib.sha256(m["content"].encode()).digest() for m in messages if m["role"] == "user"
        ]
        if not self.calls:
            self.first = users[-1]
        elif messages[-1]["content"].startswith("先ほど作成したファイルの名前"):
            self.included = (
                len(users) >= 3
                and self.first == users[0]
                and self.first != users[-1]
                and any(m["role"] == "assistant" for m in messages[1:-1])
            )
        self.calls += 1


@asynccontextmanager
async def observe_conversation(base):
    """Forward only the isolated Chat Completions route to the lab's own Ollama."""
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}/v1", base):
        raise ValueError("expected the local model fixture")
    check = ConversationCheck()
    async with httpx.AsyncClient(timeout=89, trust_env=False) as client:

        async def relay(request):
            try:
                payload = await request.json()
                check.inspect(payload["messages"])
                response = await client.post(base + "/chat/completions", json=payload)
                check.observe_response(response)
                return web.Response(
                    body=response.content,
                    status=response.status_code,
                    content_type="application/json",
                )
            except (ValueError, AttributeError, KeyError, TypeError, httpx.HTTPError):
                return web.Response(status=502)

        app = web.Application()
        app.router.add_post("/v1/chat/completions", relay)
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=3)
        await runner.setup()
        try:
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            yield f"http://127.0.0.1:{runner.addresses[0][1]}/v1", check
        finally:
            await runner.cleanup()
