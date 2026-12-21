"""Registered pages and browser-side policy."""

import asyncio
import json
import os
import re
import secrets
import stat
import sys
import tempfile
import threading
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from . import sources

URLS = {
    "work": "https://github.com/notifications",
    "personal": "https://github.com/notifications",
    "public": "https://example.com/",
}


class BrowserError(ValueError):
    pass


@dataclass(frozen=True)
class Selection:
    profile_id: str
    revision: str


@dataclass(frozen=True)
class Observation:
    """Keep what was on screen separate from what the model infers."""

    location: str
    heading: str
    body: str

    @classmethod
    async def capture(cls, page, location: str):
        main = page.locator("main:visible, [role=main]:visible")
        content = main if await main.count() == 1 else page.locator("body")
        titles = content.locator("h1:visible")
        headings = await titles.all_inner_texts()
        if headings and os.getenv("GHOSTCO_PUBLIC_VISIBLE") == "1":
            await titles.first.evaluate(
                "el => el.scrollIntoView({block:'start',behavior:'instant'})"
            )
        heading = next((label.strip() for label in headings if label.strip()), "")
        heading = " ".join(heading.split()).strip(" ¶")
        if (
            not heading
            or len(heading) > 120
            or re.search(r"[@!\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", heading)
        ):
            heading = "表示できる見出しなし"
        return cls(location, heading, (await content.inner_text())[:6000])

    def report(self, answer: str, question: str) -> str:
        label, source, text = ("見出し", "参照先", "回答")
        heading = self.heading
        if re.search("[a-zA-Z]", question) and not re.search("[ぁ-ゖァ-ヺ一-龥]", question):
            label, source, text = "Heading", "Source", "Answer"
            if heading == "表示できる見出しなし":
                heading = "No visible heading"
        return f"**{label}**　{heading}\n**{source}**　{self.location}\n\n**{text}**\n{answer}"


@dataclass(frozen=True)
class Policy:
    revision: str = "initial"
    account: str = ""
    share: bool = False
    catalog: str = ""


def require(ok):
    if not ok:
        raise BrowserError(
            "プロファイル、本人照合、設定の版、共有許可と権限分離を確認してください。"
        )


class Engine:
    def __init__(self, home: Path):
        self.root = home / "browser"
        self.lock = threading.RLock()
        self.active = set()
        self.research_uid = None

    def isolated(self):
        if sys.platform != "linux" or not self.research_uid:
            return False
        uid = os.geteuid()
        if not uid or uid == self.research_uid:
            return False
        for directory in (self.root.parent, self.root):
            info = directory.lstat()
            if not (
                stat.S_ISDIR(info.st_mode)
                and info.st_uid == uid
                and stat.S_IMODE(info.st_mode) == 0o700
            ):
                return False
        return True

    def policy(self, key: str) -> Policy:
        require(key in URLS)
        path = self.root / (key + ".json")
        if not path.exists():
            return Policy()
        try:
            data = Policy(**json.loads(path.read_text(encoding="utf8")))
        except (TypeError, ValueError, OSError):
            raise BrowserError("プロファイル設定を読み取れません。") from None
        require(
            type(data.share) is bool
            and isinstance(data.account, str)
            and isinstance(data.revision, str)
            and isinstance(data.catalog, str)
        )
        return data

    def save(self, key: str, account: str, share: bool, *, catalog: str | None = None):
        with self.lock:
            self.policy(key)
            if key != "public" and share:
                require(self.isolated() and re.fullmatch(r"[A-Za-z0-9-]{1,39}", account))
            require(
                not account or (key != "public" and re.fullmatch(r"[A-Za-z0-9-]{1,39}", account))
            )
            self.root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            revision = ""
            if key == "public" and share:
                records = sources.catalog(self.root.parent)
                if records:
                    revision = next(iter(records.values())).revision
                require(catalog is None or catalog == revision)
            policy = Policy(secrets.token_hex(16), account, share, revision)
            with tempfile.NamedTemporaryFile("w", dir=self.root, delete=False) as out:
                json.dump(vars(policy), out)
            os.replace(out.name, self.root / (key + ".json"))

    def validate(self, selection: Selection, read: bool) -> Policy:
        key = selection.profile_id
        policy = self.policy(key)
        require(policy.revision == selection.revision and (not read or policy.share))
        if key != "public":
            require(self.isolated() and policy.account)
        return policy

    @asynccontextmanager
    async def context(self, key: str, login=False, *, registered=False):
        require(key in URLS)
        require(not registered or (key == "public" and not login))
        with self.lock:
            require(key not in self.active)
            self.active.add(key)
        try:
            from playwright.async_api import async_playwright

            async with async_playwright() as pw:
                folder = ""
                if key != "public":
                    require(self.isolated())
                    profile = self.root / key
                    require(not profile.is_symlink())
                    profile.mkdir(mode=0o700, exist_ok=True)
                    if sys.platform == "linux":
                        info = profile.lstat()
                        require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700)
                    folder = str(profile.absolute())
                channel = os.getenv("GHOSTCO_BROWSER_CHANNEL") or None
                require(channel in (None, "chrome", "chromium"))
                # Ordinary profiles leave launch flags to the browser or its test fixture.
                options = {}
                if registered:
                    options = {
                        "java_script_enabled": False,
                        "args": [
                            "--disable-background-networking",
                            "--host-resolver-rules=MAP * ~NOTFOUND",
                            "--no-proxy-server",
                            "--disable-quic",
                        ],
                    }
                ctx = await pw.chromium.launch_persistent_context(
                    folder,
                    headless=not (
                        login or (key == "public" and os.getenv("GHOSTCO_PUBLIC_VISIBLE") == "1")
                    ),
                    channel=channel,
                    accept_downloads=False,
                    service_workers="block",
                    chromium_sandbox=sys.platform == "linux",
                    **options,
                )
                try:
                    yield ctx
                finally:
                    await ctx.close()
        except BrowserError:
            raise
        except ImportError:
            raise BrowserError("Playwright と Chromium をインストールしてください。") from None
        except Exception:  # noqa: BLE001 - do not expose driver messages to DM clients
            raise BrowserError("登録ページを確認できませんでした。") from None
        finally:
            with self.lock:
                self.active.discard(key)

    @staticmethod
    @asynccontextmanager
    async def login_tab(ctx):
        # Closing Chrome's last tab can race a deferred localStorage commit.
        # The blank tab has no network access, scripts or access to the login origin.
        guard = ctx.pages[0]
        await guard.set_content(
            '<!doctype html><html lang="ja"><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src &apos;none&apos;">'
            "<title>Ghost Company ｜ ログインの終了</title>"
            "<h1>ログイン用のウィンドウです</h1>"
            "<p>ログイン先のタブを閉じると、数秒後にこの画面も閉じます。</p></html>"
        )
        page = await ctx.new_page()
        yield page
        require(page.is_closed() and not guard.is_closed())
        # Chromium normally batches localStorage writes for up to five seconds.
        # Do not report a login as verified. A subsequent !check validates the account.
        await asyncio.sleep(6)
        require(not guard.is_closed())

    async def login(self, key: str):
        require(key in URLS and key != "public")
        async with self.context(key, login=True) as ctx, self.login_tab(ctx) as page:
            await page.goto(URLS[key], wait_until="domcontentloaded")
            await page.wait_for_event("close", timeout=300_000)

    async def inspect(self, selection: Selection, read: bool) -> str | Observation:
        key = selection.profile_id
        policy = self.validate(selection, read)
        url = URLS[key]
        async with asyncio.timeout(60), self.context(key) as ctx:
            page = ctx.pages[0]
            response = await page.goto(url, wait_until="domcontentloaded")
            require(response and response.ok and response.request.redirected_from is None)

            async def verify():
                require(page.url == url)
                if key != "public":
                    marker = page.locator('meta[name="user-login"]')
                    require(
                        await marker.count() == 1
                        and await marker.get_attribute("content") == policy.account
                    )
                require(page.url == url and self.validate(selection, read) == policy)

            await verify()
            if read and key == "public":
                body = await Observation.capture(page, url.removeprefix("https://"))
            else:
                body = (await page.locator("body").inner_text())[:6000] if read else ""
            await verify()
        self.validate(selection, read)
        return body
