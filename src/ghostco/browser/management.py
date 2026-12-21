"""Loopback-only operator panel. Credentials are generated for this process."""

import asyncio
import base64
import html
import secrets
from pathlib import Path
from urllib.parse import parse_qs

from . import broker, sources
from .engine import URLS, Engine, require

STYLE = Path(__file__).with_name("panel.css").read_text(encoding="utf-8")
LOGO = Path(__file__).with_name("ghost-company.svg").read_text(encoding="utf-8")


LANG_PATHS = {"ja": "/?lang=ja", "en": "/?lang=en"}


def preferred_language(header: str) -> str:
    best, quality = "ja", 0.0
    for item in header.lower().split(","):
        tag, sep, weight = item.strip().partition(";")
        lang = tag.strip().split("-", 1)[0]
        if lang not in LANG_PATHS:
            continue
        try:
            q = float(weight.strip().removeprefix("q=")) if sep else 1.0
        except ValueError:
            continue
        if quality < q <= 1:
            best, quality = lang, q
    return best


class Panel:
    def __init__(self, engine: Engine, port: int, *, plain: bool = False):
        self.plain = plain
        self.engine = engine
        self.host = f"127.0.0.1:{port}"
        self.nonce = secrets.token_urlsafe(20)
        self.password = secrets.token_urlsafe(24)

    def form(self, lang: str = "ja"):
        action = LANG_PATHS[lang]

        def tr(ja, en):
            return en if lang == "en" else ja

        title = tr("登録ページの管理", "Manage registered pages")
        local = tr("ローカル管理", "Local management")
        intro = tr(
            "共有を許可したページだけ、質問のたびに本文を最大6,000文字までモデルに送ります。ログインだけでは共有されません。",
            "For each question, the model receives up to 6,000 characters of text from the page "
            "you choose to share. Signing in alone does not enable sharing.",
        )
        languages = "".join(
            f'<a href="{LANG_PATHS[code]}" lang="{code}" hreflang="{code}"'
            + (' aria-current="page"' if lang == code else "")
            + f">{name}</a>"
            for code, name in (("ja", "日本語"), ("en", "English"))
        )
        flag = " data-plain" if self.plain else ""
        parts = [
            (
                f'<!doctype html><html lang="{lang}"{flag}><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                f"<title>{title} | Ghost Company</title>"
            ),
            f'<style nonce="{self.nonce}">{STYLE}</style>',
            (
                f"<header><nav>{LOGO}<strong>Ghost Company</strong><span>{local}</span>"
                f'<div class="languages">{languages}</div></nav></header>'
            ),
            f"<main><h1>{title}</h1><p>{intro}</p><section>",
        ]
        isolated = self.engine.isolated()
        if not isolated:
            restriction = tr(
                "OSの権限分離が必要です。この環境で共有できるのは公開ページだけです。"
                "仕事用・個人用を使うには、管理者にLinuxでブラウザ担当と調査担当の"
                "別々のユーザーを用意してもらってください。",
                "Only public pages can be shared here. To use work or personal profiles, "
                "ask your administrator to set up separate Linux users for browsing and research. ",
            )
            guide = tr("管理者向けの設定手順（GitHub）", "Administrator setup guide (GitHub)")
            parts.append(
                f'<p class="restriction">{restriction}'
                '<a href="https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/docs/browser.md" '
                f'target="_blank" rel="noopener noreferrer">{guide}</a></p>'
            )
        descriptions = {
            "work": tr("仕事用・専用プロファイル", "Dedicated work profile"),
            "personal": tr("個人用・専用プロファイル", "Dedicated personal profile"),
            "public": tr("公開ページ・毎回リセット", "Public page · resets each time"),
        }
        login = tr("手動ログイン", "Sign in manually")
        share = tr("本文をモデルに共有", "Share page text with the model")
        save = tr("保存", "Save")
        revoke = tr("共有を撤回", "Revoke sharing")
        for key, url in URLS.items():
            policy = self.engine.policy(key)
            disabled = key != "public" and not isolated
            enabled = policy.share and not disabled
            checked = "checked" if enabled else ""
            label, badge = (
                (tr("共有不可", "Unavailable"), "blocked")
                if disabled
                else (
                    (tr("共有中", "Sharing on"), "active")
                    if enabled
                    else (tr("共有オフ", "Sharing off"), "")
                )
            )
            pages = ""
            hidden = ""
            if key == "public":
                try:
                    locations = sources.catalog(self.engine.root.parent)
                except ValueError:
                    locations = {}
                    pages = (
                        "<p>"
                        + tr(
                            "登録一覧を読み込めません。共有は撤回できます。",
                            "The registered list is unavailable. You can still revoke sharing.",
                        )
                        + "</p>"
                    )
                if locations:
                    revision = next(iter(locations.values())).revision
                    hidden = f'<input type="hidden" name="catalog" value="{revision}">'
                    summary = tr(
                        "共有の対象になる登録サイト", "Registered sites covered by sharing"
                    )
                    entries = []
                    for alias, location in locations.items():
                        links = "".join(
                            f"<li>{html.escape(u)}</li>" for u in (location.start, *location.links)
                        )
                        entries.append(
                            f"<code>!profile public {html.escape(alias)}</code><ul>{links}</ul>"
                        )
                    pages = f"<details><summary>{summary} ({len(entries)})</summary>{''.join(entries)}</details>"
                    if policy.share and policy.catalog != revision:
                        pages += (
                            "<p>"
                            + tr(
                                "登録先が変わりました。一覧を確認して保存するまで追加サイトの本文は共有されません。",
                                "The list changed. Registered sites stay off until you review the list and save.",
                            )
                            + "</p>"
                        )
            parts.append(
                f'<form method="post" action="{action}"><div><h2>{key}<em class="{badge}">{label}</em></h2>'
                f'<span class="url">{url}</span><small>{descriptions[key]}</small></div>'
                f'<div><input type="hidden" name="key" value="{key}">{hidden}'
            )
            if not disabled and key != "public":
                parts.append(
                    f'<label>GitHub ID <input type="text" name="account" autocomplete="off" maxlength="39" value="{html.escape(policy.account)}"></label> '
                    f'<button name="op" value="login">{login}</button>'
                )
            if disabled and not policy.share:
                parts.append("</div></form>")
                continue
            parts.append('<div class="actions">')
            if not disabled:
                parts.append(
                    f'<label><input type="checkbox" name="share" {checked}>{share}</label>'
                    f'<button name="op" value="save">{save}</button>'
                )
            if policy.share:
                parts.append(f'<button name="op" value="revoke">{revoke}</button>')
            parts.append(f"</div></div>{pages}</form>")
        warning = tr(
            "共有を撤回しても、送信済みの本文は取り消せません。",
            "Revoking sharing cannot recall text already sent to the model.",
        )
        close_tab = tr(
            "手動ログイン後はタブを閉じてください。", "Close the tab after signing in manually."
        )
        resume = tr(
            "再共有するには「本文をモデルに共有」にチェックを入れて保存します。",
            f"To resume sharing, select “{share}” and click Save.",
        )
        select = tr(
            "設定を変えた後は新規 DM でプロファイルを選び直してください。",
            "After changing settings, select your profile again in a new DM.",
        )
        check = tr(
            "同じスレッドで <code>!check</code> を送ると、登録URLを確認します。"
            "仕事用・個人用では、ログイン中のGitHub IDも登録内容と照合します。",
            "Send <code>!check</code> in the same thread to verify the registered URL. "
            "For work and personal profiles, this also checks that the signed-in GitHub ID "
            "matches the registered one.",
        )
        parts.append(
            f"</section><footer><strong>{warning}</strong>"
            + (f"<p>{close_tab}</p>" if isolated else "")
            + f"<p>{resume}</p><ol><li>{select}"
            '<div class="commands"><code>!profile public</code><code>!profile work</code>'
            "<code>!profile personal</code></div></li>"
            f"<li>{check}</li></ol></footer></main></html>"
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
            self.engine.save(
                key,
                fields.get("account", [""])[0],
                fields.get("share") == ["on"],
                catalog=fields.get("catalog", [""])[0],
            )

    async def handle(self, reader, writer):
        status, content = "403 Forbidden", "操作を拒否しました。"
        redirect = "/"
        mime = "text/html; charset=utf-8"
        try:
            async with asyncio.timeout(5):
                raw = (await reader.readuntil(b"\r\n\r\n")).decode("ascii").split("\r\n")
                method, path, version = raw[0].split()
                require(version == "HTTP/1.1" and method in ("GET", "POST"))
                headers = {}
                for line in raw[1:-2]:
                    name, value = line.split(":", 1)
                    require(name.lower() not in headers)
                    headers[name.lower()] = value.strip()
                lang = preferred_language(headers.get("accept-language", ""))
                if path in LANG_PATHS.values():
                    lang = path.removeprefix("/?lang=")
                message, back = (
                    (
                        "Request denied. Check your settings and try again.",
                        "Back to local management",
                    )
                    if lang == "en"
                    else (
                        "操作を拒否しました。設定を確認して再度お試しください。",
                        "ローカル管理に戻る",
                    )
                )
                content = (
                    f'<!doctype html><html lang="{lang}"><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width, initial-scale=1">'
                    f'<title>{message}</title><p>{message}</p><a href="{LANG_PATHS[lang]}">{back}</a></html>'
                )
                require(path in {"/", "/ghost-office.png"} or path in LANG_PATHS.values())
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
                redirect = LANG_PATHS[lang]
                status, content = "303 See Other", ""
            else:
                content = self.form(lang)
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
                "303 See Other": f"Location: {redirect}\r\n",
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
