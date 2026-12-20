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
class Policy:
    revision: str = "initial"
    account: str = ""
    share: bool = False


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
        )
        return data

    def save(self, key: str, account: str, share: bool):
        with self.lock:
            self.policy(key)
            if key != "public" and share:
                require(self.isolated() and re.fullmatch(r"[A-Za-z0-9-]{1,39}", account))
            require(
                not account or (key != "public" and re.fullmatch(r"[A-Za-z0-9-]{1,39}", account))
            )
            self.root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            policy = Policy(secrets.token_hex(16), account, share)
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
    async def context(self, key: str, login=False):
        require(key in URLS)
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
                ctx = await pw.chromium.launch_persistent_context(
                    folder,
                    headless=not login,
                    channel=channel,
                    accept_downloads=False,
                    service_workers="block",
                    chromium_sandbox=sys.platform == "linux",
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

    async def inspect(self, selection: Selection, read: bool) -> str:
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
            body = await page.locator("body").inner_text() if read else ""
            await verify()
        self.validate(selection, read)
        return body[:6000]
