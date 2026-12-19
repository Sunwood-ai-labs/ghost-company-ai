"""Loopback-only operator panel. Credentials are generated for this process."""

import asyncio
import base64
import html
import secrets
from pathlib import Path
from urllib.parse import parse_qs

from . import broker
from .engine import URLS, Engine, require


class Panel:
    def __init__(self, engine: Engine, port: int):
        self.engine = engine
        self.host = f"127.0.0.1:{port}"
        self.password = secrets.token_urlsafe(24)

    def form(self):
        parts = [
            "<h1>登録ページの管理</h1>",
            "<p>保存すると既存スレッドの選択は無効になります。ログイン後はタブを閉じてください。</p>",
        ]
        for key, url in URLS.items():
            policy = self.engine.policy(key)
            disabled = key != "public" and not self.engine.isolated()
            checked = "checked" if policy.share and not disabled else ""
            parts.append(
                f'<form method="post"><h2>{key}</h2><p>{url}</p>'
                f'<input type="hidden" name="key" value="{key}">'
            )
            if disabled:
                parts.append("<p>権限分離を確認できないため共有できません。</p>")
            elif key != "public":
                parts.append(
                    f'<label>GitHub ID <input name="account" value="{html.escape(policy.account)}"></label>'
                    '<button name="op" value="login">手動ログイン</button>'
                )
            if not disabled:
                parts.append(
                    f'<label><input type="checkbox" name="share" {checked}>本文をモデルに共有</label>'
                    '<button name="op" value="save">保存</button>'
                )
            parts.append('<button name="op" value="revoke">共有を撤回</button></form>')
        return "".join(parts)

    async def apply(self, body: str):
        fields = parse_qs(body, keep_blank_values=True, max_num_fields=4)
        require(all(len(values) == 1 for values in fields.values()))
        key, op = fields["key"][0], fields["op"][0]
        require(key in URLS)
        if op == "login":
            await self.engine.login(key)
        elif op == "revoke":
            self.engine.save(key, self.engine.policy(key).account, False)
        else:
            require(op == "save")
            self.engine.save(key, fields.get("account", [""])[0], fields.get("share") == ["on"])

    async def handle(self, reader, writer):
        status, content = "403 Forbidden", "操作を拒否しました。"
        try:
            async with asyncio.timeout(5):
                raw = (await reader.readuntil(b"\r\n\r\n")).decode("ascii").split("\r\n")
                method, path, version = raw[0].split()
                require(path == "/" and version == "HTTP/1.1" and method in ("GET", "POST"))
                headers = {}
                for line in raw[1:-2]:
                    name, value = line.split(":", 1)
                    require(name.lower() not in headers)
                    headers[name.lower()] = value.strip()
                require(headers["host"] == self.host and "transfer-encoding" not in headers)
                auth = "Basic " + base64.b64encode(f"admin:{self.password}".encode()).decode()
                if not secrets.compare_digest(headers.get("authorization", ""), auth):
                    status = "401 Unauthorized"
                    return
                if method == "POST":
                    require(headers["origin"] == f"http://{self.host}")
                    require(headers["content-type"] == "application/x-www-form-urlencoded")
                    size = int(headers["content-length"])
                    require(0 < size <= 1024)
                    body = (await reader.readexactly(size)).decode("ascii")
            if method == "POST":
                await self.apply(body)
                status, content = "303 See Other", ""
            else:
                content = self.form()
                status = "200 OK"
        except (
            KeyError,
            ValueError,
            OSError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
        ):
            pass
        finally:
            extra = {
                "401 Unauthorized": 'WWW-Authenticate: Basic realm="Ghost Company"\r\n',
                "303 See Other": "Location: /\r\n",
            }.get(status, "")
            writer.write(
                (
                    f"HTTP/1.1 {status}\r\n{extra}Connection: close\r\n"
                    "Content-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\n"
                    "Content-Security-Policy: default-src 'none'; form-action 'self'; frame-ancestors 'none'\r\n"
                    f"\r\n{content}"
                ).encode()
            )
            writer.close()


async def _run(home: Path, port: int, research_uid: int | None):
    require(1 <= port <= 65535)
    panel = Panel(Engine(home), port)
    server = await asyncio.start_server(panel.handle, "127.0.0.1", port, limit=8192)
    async with server, asyncio.TaskGroup() as tasks:
        if research_uid is not None:
            tasks.create_task(broker.serve(panel.engine, research_uid))
        print(f"http://{panel.host}/  admin  {panel.password}", flush=True)
        await server.serve_forever()


def run(home: Path, port: int, research_uid: int | None):
    asyncio.run(_run(home, port, research_uid))
