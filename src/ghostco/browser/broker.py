"""Linux abstract Unix sockets. The kernel authenticates both endpoints."""

import asyncio
import json
import os
import socket
import struct
import sys

from .engine import URLS, BrowserError, Engine, Selection, require


def address(uid: int) -> str:
    return f"\0ghostco.browser.v1.{uid}"


def authenticate(sock, expected: int):
    require(sys.platform == "linux" and expected > 0 and os.geteuid() not in (0, expected))
    credentials = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
    _, uid, _ = struct.unpack("3i", credentials)
    require(uid == expected)


def request(uid: int, op: str, selection: Selection) -> str:
    try:
        require(sys.platform == "linux")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(5 if op in ("select", "validate") else 70)
            client.connect(address(uid))
            authenticate(client, uid)
            client.sendall(
                json.dumps([op, selection.profile_id, selection.revision]).encode() + b"\n"
            )
            with client.makefile("rb") as stream:
                result = json.loads(stream.readline(100_000))
            require(isinstance(result, str))
            return result
    except (OSError, ValueError):
        raise BrowserError("ブラウザ側の接続、本人照合、版と共有許可を確認してください。") from None


async def dispatch(engine: Engine, message: list) -> str:
    require(type(message) is list and len(message) == 3 and all(type(v) is str for v in message))
    op, key, revision = message
    require(engine.isolated() and key in URLS and key != "public")
    if op == "select":
        return engine.policy(key).revision
    selection = Selection(key, revision)
    if op == "validate":
        engine.validate(selection, True)
        return ""
    require(op in ("check", "read"))
    return await engine.inspect(selection, op == "read")


async def serve(engine: Engine, research_uid: int):
    require(sys.platform == "linux")
    import pwd

    require(pwd.getpwuid(research_uid).pw_uid == research_uid)
    engine.root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    engine.root.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(research_uid > 0 and os.geteuid() not in (0, research_uid))

    async def handle(reader, writer):
        try:
            authenticate(writer.get_extra_info("socket"), research_uid)
            line = await asyncio.wait_for(reader.readline(), 3)
            result = await dispatch(engine, json.loads(line))
            writer.write(json.dumps(result).encode() + b"\n")
            await writer.drain()
        except (ValueError, OSError, asyncio.IncompleteReadError):
            # Close without returning browser errors, account identifiers or paths.
            return
        finally:
            writer.close()

    server = await asyncio.start_unix_server(handle, address(os.geteuid()), limit=512)
    async with server:
        engine.research_uid = research_uid
        try:
            require(engine.isolated())
            await server.serve_forever()
        finally:
            engine.research_uid = None
