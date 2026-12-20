"""Loopback-only operator panel. Credentials are generated for this process."""

import asyncio
import base64
import html
import secrets
from pathlib import Path
from urllib.parse import parse_qs

from . import broker
from .engine import URLS, Engine, require

STYLE = Path(__file__).with_name("panel.css").read_text(encoding="utf-8")
LOGO = Path(__file__).with_name("ghost-company.svg").read_text(encoding="utf-8")


class Panel:
    def __init__(self, engine: Engine, port: int, *, plain: bool = False):
        self.plain = plain
        self.engine = engine
        self.host = f"127.0.0.1:{port}"
        self.nonce = secrets.token_urlsafe(20)
        self.password = secrets.token_urlsafe(24)

    def form(self):
        flag = " data-plain" if self.plain else ""
        parts = [
            (
                f'<!doctype html><html lang="ja"{flag}><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                "<title>登録ページの管理 | Ghost Company</title>"
            ),
            f'<style nonce="{self.nonce}">{STYLE}</style>',
            f"<header><nav>{LOGO}<strong>Ghost Company</strong><span>ローカル管理</span></nav></header>",
            "<main><h1>登録ページの管理</h1>",
            "<p>共有を許可したページだけ、質問のたびに本文を最大6,000文字までモデルに送ります。ログインだけでは共有されません。</p><section>",
        ]
        isolated = self.engine.isolated()
        if not isolated:
            parts.append(
                '<p class="restriction">OSの権限分離が必要です。この環境で共有できるのは公開ページだけです。'
                "仕事用・個人用を使うには、管理者にLinuxでブラウザ担当と調査担当の"
                "別々のユーザーを用意してもらってください。"
                '<a href="https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/docs/browser.md" '
                'target="_blank" rel="noopener noreferrer">管理者向けの設定手順（GitHub）</a></p>'
            )
        descriptions = {
            "work": "仕事用・専用プロファイル",
            "personal": "個人用・専用プロファイル",
            "public": "公開ページ・毎回リセット",
        }
        for key, url in URLS.items():
            policy = self.engine.policy(key)
            disabled = key != "public" and not isolated
            enabled = policy.share and not disabled
            checked = "checked" if enabled else ""
            label, badge = (
                ("共有不可", "blocked")
                if disabled
                else (("共有中", "active") if enabled else ("共有オフ", ""))
            )
            parts.append(
                f'<form method="post"><div><h2>{key}<em class="{badge}">{label}</em></h2>'
                f'<span class="url">{url}</span><small>{descriptions[key]}</small></div>'
                f'<div><input type="hidden" name="key" value="{key}">'
            )
            if not disabled and key != "public":
                parts.append(
                    f'<label>GitHub ID <input type="text" name="account" autocomplete="off" maxlength="39" value="{html.escape(policy.account)}"></label> '
                    '<button name="op" value="login">手動ログイン</button>'
                )
            if disabled and not policy.share:
                parts.append("</div></form>")
                continue
            parts.append('<div class="actions">')
            if not disabled:
                parts.append(
                    f'<label><input type="checkbox" name="share" {checked}>本文をモデルに共有</label>'
                    '<button name="op" value="save">保存</button>'
                )
            if policy.share:
                parts.append('<button name="op" value="revoke">共有を撤回</button>')
            parts.append("</div></div></form>")
        parts.append(
            "</section><footer><strong>共有を撤回しても、送信済みの本文は取り消せません。</strong>"
            + ("<p>手動ログイン後はタブを閉じてください。</p>" if isolated else "")
            + "<p>再共有するには「本文をモデルに共有」にチェックを入れて保存します。</p>"
            "<ol><li>設定を変えた後は新規 DM でプロファイルを選び直してください。"
            '<div class="commands"><code>!profile public</code><code>!profile work</code>'
            "<code>!profile personal</code></div></li>"
            "<li>同じスレッドで <code>!check</code> を送ると、登録URLを確認します。"
            "仕事用・個人用では、ログイン中のGitHub IDも登録内容と照合します。</li></ol>"
            "</footer></main></html>"
        )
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
        mime = "text/html; charset=utf-8"
        try:
            async with asyncio.timeout(5):
                raw = (await reader.readuntil(b"\r\n\r\n")).decode("ascii").split("\r\n")
                method, path, version = raw[0].split()
                require(version == "HTTP/1.1" and method in ("GET", "POST"))
                require(path in {"/", "/ghost-office.png"})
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
                if path == "/ghost-office.png":
                    require(method == "GET" and not self.plain)
                    content = Path(__file__).with_name("ghost-office.png").read_bytes()
                    mime = "image/png"
                    status = "200 OK"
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
            payload = content if isinstance(content, bytes) else content.encode()
            writer.write(
                (
                    f"HTTP/1.1 {status}\r\n{extra}Connection: close\r\n"
                    f"Content-Type: {mime}\r\nContent-Length: {len(payload)}\r\n"
                    "X-DNS-Prefetch-Control: off\r\nX-Content-Type-Options: nosniff\r\nCache-Control: no-store\r\n"
                    f"Content-Security-Policy: default-src 'none'; img-src 'self'; style-src 'nonce-{self.nonce}'; form-action 'self'; frame-ancestors 'none'\r\n"
                    "\r\n"
                ).encode()
                + payload
            )
            try:
                async with asyncio.timeout(5):
                    await writer.drain()
            except (ConnectionError, TimeoutError):
                pass
            finally:
                writer.close()


async def _run(home: Path, port: int, research_uid: int | None, *, plain: bool = False):
    require(1 <= port <= 65535)
    panel = Panel(Engine(home), port, plain=plain)
    server = await asyncio.start_server(panel.handle, "127.0.0.1", port, limit=8192)
    async with server, asyncio.TaskGroup() as tasks:
        if research_uid is not None:
            tasks.create_task(broker.serve(panel.engine, research_uid))
        print(f"http://{panel.host}/  admin  {panel.password}", flush=True)
        await server.serve_forever()


def run(home: Path, port: int, research_uid: int | None, *, plain: bool = False):
    asyncio.run(_run(home, port, research_uid, plain=plain))
