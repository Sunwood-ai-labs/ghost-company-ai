"""Real touch input in the disposable lab. Never connect this client to a configured site."""

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from playwright.async_api import async_playwright

from tools.acceptance import require
from tools.drive_evidence import approval_files, checked_vote
from tools.lab_inference import phase
from tools.lab_mattermost import Lab, local_site
from tools.lab_office_screen import _prepare_user, _shot, lab_chrome, lab_session


def can_confirm(request, room, kind, message):
    return (
        room == "lab-office"
        and kind == "P"
        and request.startswith("@all ")
        and "チャンネル全体へ通知を行う" in message
        and "@all" in message
        and "@channel" in message
    )


def matching_post(rows, seen, uid, channel, root, text):
    hits = [p for p in rows if p["id"] not in seen and p["user_id"] == uid and p["message"] == text]
    if not hits:
        return None
    require(len(hits) == 1)
    post = hits[0]
    require(
        post["root_id"] == root
        and post["channel_id"] == channel
        and not post["edit_at"]
        and not post["delete_at"]
        and not post["type"]
        and not post["props"].get("from_webhook")
    )
    return post


def check_prompt(mm, post, root, message, ticket, rendered):
    require(root and re.fullmatch("[0-9a-f]{8}", ticket))
    require(matching_post([post], set(), mm.bot, mm.dm, root, message) is post)
    require(post["props"].get("ghostco_kind") == "approval" and post["props"].get("ghostco_drive"))
    require(message.startswith(("承認待ち　Dev ", "承認待ち　QA ")))
    require("```" not in message and "~~~" not in message)
    require(message.count("!approve") == message.count("!reject") == 1)
    require(message.splitlines()[-2:] == [f"!approve {ticket}", f"!reject {ticket}"])
    require(" ".join(message.split()) in " ".join(rendered.split()))


@asynccontextmanager
async def phone(mm):
    require(isinstance(mm, Lab) and local_site(mm.site.removeprefix("http://")) == mm.site)
    require(str(mm.client.base_url).rstrip("/") == mm.site and mm.admin and mm.owner)
    await _prepare_user(mm, mm.owner, mm.admin)
    async with async_playwright() as pw:
        browser = await lab_chrome(pw)
        try:
            context = await browser.new_context(
                viewport={"width": 390, "height": 844},
                device_scale_factor=3,
                # Match the fixed CSS viewport used by the narrow Web App layout suite.
                has_touch=True,
                locale="ja-JP",
                service_workers="block",
            )
            await lab_session(mm, context)
            page = await context.new_page()
            page.set_default_timeout(11000)
            try:
                yield Phone(mm, page)
            except Exception:
                # Bounded diagnostics. Never log text, account IDs, URLs or the contents of a draft.
                if not page.is_closed():
                    print(
                        "LAYOUT",
                        await page.evaluate("""() => [innerWidth, innerHeight,
                        document.documentElement.scrollWidth, navigator.maxTouchPoints,
                        !!document.querySelector('#threadViewerScrollContainer'),
                        !!document.querySelector('.post__body .post-message__text'),
                        document.querySelectorAll('[role=dialog] button').length]"""),
                        flush=True,
                    )
                for selector in (
                    "#post_textbox",
                    "#reply_textbox",
                    ".SendMessageButton",
                    ".gc-private-open",
                    "#rhsContainer",
                    '[role="dialog"]',
                ):
                    if not page.is_closed():
                        print(
                            "VISIBLE",
                            selector,
                            await page.locator(selector + ":visible").count(),
                            flush=True,
                        )
                raise
        finally:
            await browser.close()


class Phone:
    def __init__(self, mm, page):
        self.mm = mm
        self.page = page

    async def open(self, *, room=False):
        page = self.page
        path = "channels/lab-office" if room else "messages/@rin"
        await page.goto(
            f"{self.mm.site}/labteam/{path}", wait_until="domcontentloaded", timeout=18000
        )
        editor = page.locator("#create_post #post_textbox:visible")
        chooser = page.get_by_text(
            re.compile(
                r"^(ブラウザで閲覧する|view in browser|use browser|open in browser)$", re.IGNORECASE
            )
        ).first
        await editor.or_(chooser).first.wait_for(timeout=18000)
        if await chooser.is_visible():
            await chooser.tap()
        await editor.wait_for()
        await self.dismiss()
        width, height, points = await page.evaluate(
            "[innerWidth,innerHeight,navigator.maxTouchPoints]"
        )
        phase(f"CSS viewport {width}x{height} touch points={points}")
        require((width, height) == (390, 844) and points > 0)
        phase("390x844 Chrome touch composer ready")

    async def dismiss(self):
        labels = re.compile(
            r"^(了解|了解しました|わかりました|スキップ|あとで|いいえ、自分で調べます|got it|skip tour|skip)$",
            re.IGNORECASE,
        )
        for _ in range(3):
            btn = self.page.get_by_role("button", name=labels).first
            if not await btn.is_visible():
                break
            await btn.tap(timeout=3000)
            await btn.wait_for(state="hidden", timeout=3000)

    async def send(self, text, root="", *, channel=None):
        """The only write is a user gesture on Mattermost's Send button. No retries."""
        channel = channel or self.mm.dm
        require(self.page.url.startswith(self.mm.site + "/labteam/"))
        editor = self.page.locator(
            "#reply_textbox:visible" if root else "#create_post #post_textbox:visible"
        )
        await editor.wait_for()
        await self.dismiss()
        require(not await editor.input_value())
        seen = {p["id"] for p in await self.mm.posts(channel)}
        await editor.tap()
        await editor.fill(text)
        require(await editor.input_value() == text)
        parent = (
            self.page.locator("#rhsContainer:visible, .sidebar--right:visible").first
            if root
            else self.page.locator("#create_post")
        )
        button = parent.locator("button.SendMessageButton:visible")
        phase("tap thread send" if root else "tap main send")
        await button.tap()
        if not root and channel != self.mm.dm and text.startswith("@all "):
            # The six-member private room triggers the standard notification warning.
            room = await self.mm.api(f"/channels/{channel}")
            require(room["id"] == channel)
            dialog = self.page.locator('[role="dialog"]:visible').filter(
                has_text="チャンネル全体へ通知を行う"
            )
            await dialog.wait_for(timeout=6000)
            require(can_confirm(text, room["name"], room["type"], await dialog.inner_text()))
            await dialog.get_by_role("button", name="確認", exact=True).tap()
            await dialog.wait_for(state="hidden")
            phase("confirmed the channel notification in the six-member private room")
        async with asyncio.timeout(12):
            for _ in range(35):
                post = matching_post(
                    await self.mm.posts(channel), seen, self.mm.owner, channel, root, text
                )
                if post:
                    await self.page.wait_for_function(
                        "el => el.value === ''", arg=await editor.element_handle(), timeout=5000
                    )
                    return post["id"]
                await asyncio.sleep(0.25)
        raise TimeoutError

    async def thread(self, root):
        require(re.fullmatch("[a-z0-9]{26}", root))
        card = self.page.locator(f'[id$="{root}"]')
        reply = (
            card.locator(
                'button:visible, [class*="reply-count"]:visible, [id*="replyCount"]:visible'
            )
            .filter(has_text=re.compile("返信|repl(?:y|ies)", re.IGNORECASE))
            .first
        )
        await reply.wait_for()
        await self.dismiss()
        await reply.tap()
        await self.page.locator("#reply_textbox:visible").wait_for()
        await self.dismiss()

    async def private(self, root, expected):
        await self.thread(root)
        entry = self.page.locator("#threadViewerScrollContainer .gc-private-open:visible")
        await entry.wait_for()
        await self.dismiss()
        require(re.fullmatch("[a-z0-9]{26}", expected))
        async with self.page.expect_request(f"{self.mm.site}/labteam/pl/{expected}", timeout=10000):
            await entry.tap()
        await self.page.locator("#reply_textbox:visible").wait_for()
        await self.dismiss()
        phase("tapped room reply count and private DM action")

    async def visible(self, post, word):
        require(re.fullmatch("[a-z0-9]{26}", post["id"]))
        node = (
            self.page.locator(f'#threadViewerScrollContainer [id$="{post["id"]}"]')
            .filter(has_text=word)
            .last
        )
        await node.wait_for()
        expand = node.get_by_text("さらに表示", exact=True).last
        if await expand.is_visible():
            await expand.tap()
            await expand.wait_for(state="hidden")
        await node.scroll_into_view_if_needed()
        await self.dismiss()
        require(await self.page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
        return await node.inner_text()

    @asynccontextmanager
    async def preview(self, post, source):
        """Tap the first file on this reply and inspect the exact posted revision."""
        ref = json.loads(post["props"]["ghostco_drive"])[0]
        require(re.fullmatch("[0-9a-f]{32}", ref["id"]))
        require(post["channel_id"] == self.mm.dm and post["user_id"] == self.mm.bot)
        require(re.fullmatch("[a-z0-9]{26}", post["id"]))
        card = self.page.locator(f'#threadViewerScrollContainer [id$="{post["id"]}"]')
        button = card.locator("button[data-gc-file]:visible").first
        await button.wait_for()
        require(await button.get_attribute("data-gc-file") == ref["id"])
        require("資料を開く" in await button.inner_text())
        dialog = self.page.locator("section.gc-library:visible")
        require(not await dialog.count())
        await button.tap()
        await dialog.wait_for()
        try:
            preview = dialog.locator('pre[data-drive="preview"]')
            await preview.wait_for()
            await preview.scroll_into_view_if_needed()
            require(await dialog.locator("h3").inner_text() == ref["name"])
            require(
                await dialog.locator('[data-drive="version"]').input_value() == str(ref["version"])
            )
            require(await preview.inner_text() == source)
            require(
                await preview.evaluate("""el => {
                const r = el.getBoundingClientRect();
                return r.top < innerHeight && r.bottom > 0 && r.left < innerWidth && r.right > 0
                    && document.documentElement.scrollWidth <= innerWidth + 1;
            }""")
            )
            yield preview
        finally:
            await self.page.keyboard.press("Escape")
            await dialog.wait_for(state="hidden")

    async def vote(self, root, prompt, ticket):
        async def current_prompt():
            rendered = await self.visible(prompt, "!approve")
            current = await self.mm.api(f"/posts/{prompt['id']}")
            require(current["id"] == prompt["id"])
            check_prompt(self.mm, current, root, prompt["message"], ticket, rendered)
            require(current["props"]["ghostco_drive"] == prompt["props"]["ghostco_drive"])
            return current

        current = await current_prompt()
        source, _ = await approval_files(self.mm, current)
        require(await checked_vote(self.mm, current, source) == ticket)
        async with self.preview(current, source):
            phase("opened the posted source revision and checked the full preview")
        await current_prompt()
        sent = await self.send("!approve " + ticket, root)
        phase("matching bot prompt visible and vote confirmed in its DM thread")
        return sent

    async def capture(self, name, *, verify_masked=None):
        if out := os.getenv("GHOSTCO_SCREEN_DIR"):
            dest = Path(out)
            dest.mkdir(parents=True, exist_ok=True)
            # Redact only disposable authorization and decision codes, then restore
            # the page. This never edits the underlying post or the downloaded bytes.
            restore = await self.page.evaluate_handle(r"""() => {
                const saved=[];
                const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
                for (let i=0;i<50000 && walker.nextNode();i++){
                    const n=walker.currentNode;
                    const s=n.data;
                    const prev=n.previousSibling;
                    const prefix=prev?.matches?.("strong.gc-chat-command") ? prev.textContent : "";
                    const masked=(prefix+s).replace(/(!(?:approve|reject) )[\da-f]{8}\b/gi,"$1XXXXXXXX")
                        .replace(/(!(?:adopt|revise|decline) )R-[A-F0-9]{4}-[A-F0-9]{4}\b/g,"$1R-XXXX-XXXX")
                        .slice(prefix.length);
                    if (s!==masked) { saved.push([n,s]); n.data=masked; }
                }
                return ()=>{for (const [n,s] of saved) n.data=s;};
            }""")
            try:
                if verify_masked is not None:
                    await verify_masked()
                shown = await self.page.locator("body").inner_text()
                require(
                    not re.search(
                        r"!(approve|reject)\s+[a-f0-9]{8}|!(adopt|revise|decline)\s+(R-[a-f0-9]{4}-[a-f0-9]{4}|P[a-f0-9]{63})",
                        shown,
                        re.IGNORECASE,
                    )
                )
                if verify_masked is not None:
                    # Reject incomplete or split codes even when the raw-code regex misses them.
                    require(
                        not re.search(r"!(?:approve|reject)\b(?! XXXXXXXX\b)", shown, re.IGNORECASE)
                    )
                await _shot(self.page, self.mm, dest / f"office-touch-{name}.png")
            finally:
                await restore.evaluate("restore=>restore()")
                await restore.dispose()
