"""NE-01..03. Synthetic room fixtures, followed by observer-only touch journeys."""

import asyncio
import re
from time import monotonic

from tools.journey_ui import observed, walkthrough
from tools.lab_office_screen import _shot


def _require(condition):
    if not condition:
        raise RuntimeError("newcomer check failed")


async def _seed(mm, room_url):
    _require(re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", mm.site))
    _require(str(mm.client.base_url).rstrip("/") == mm.site and mm.owner != mm.third)
    match = re.fullmatch(re.escape(mm.site) + r"/labteam/channels/([a-z0-9_-]+)", room_url)
    _require(match)
    slug = match[1]
    team = await mm.api("/teams/name/labteam")
    room = await mm.api(f"/teams/{team['id']}/channels/name/{slug}", token=mm.other)
    channel = room["id"]
    _require(room["type"] == "P" and room["team_id"] == team["id"] and room["name"] == slug)
    for uid in (mm.owner, mm.third, mm.bot):
        member = await mm.api(f"/channels/{channel}/members/{uid}")
        _require(member["user_id"] == uid and member["channel_id"] == channel)

    async def post(text, root="", state=""):
        props = {"ghostco_owner": mm.owner, "ghostco_state": state} if root else {}
        data = {"channel_id": channel, "root_id": root, "message": text, "props": props}
        created = await mm.api("/posts", data, token=mm.token if root else mm.admin)
        saved = await mm.api(f"/posts/{created['id']}", token=mm.other)
        _require(saved["id"] == created["id"] and saved["channel_id"] == channel)
        _require(saved["user_id"] == (mm.bot if root else mm.owner))
        _require(saved["root_id"] == root and saved["message"] == text)
        _require(all(saved["props"].get(k) == v for k, v in props.items()))
        return saved

    search = await post("検索欄 / Search field")
    notice = await post("通知欄 / Notification panel")
    old = await post("G-4202-0001 調査開始 / Investigation started.", search["id"], "PLANNING")
    latest = await post(
        "G-4202-0001 検査済み・未反映 / Checks passed. Not deployed.", search["id"], "DONE"
    )
    waiting = await post("G-4203-0001 承認待ち / Awaiting approval.", notice["id"], "WAITING")
    thread = await mm.api(f"/posts/{search['id']}/thread", token=mm.other)
    _require(set(thread["posts"]) == {p["id"] for p in (search, old, latest)})
    _require(old["create_at"] < latest["create_at"])
    return search, notice, old, latest, waiting


async def _dismiss(page):
    labels = re.compile(
        r"^(got it|skip tour|skip|maybe later|no, I'll explore on my own)$", re.IGNORECASE
    )
    button = page.get_by_role("button", name=labels).first
    for _ in range(3):
        if not await button.is_visible():
            break
        await button.tap(timeout=3000)


def _row(scope, post):
    key = post["id"]
    return (
        scope.locator(f'[id$="{key}"]:visible, [data-testid$="{key}"]:visible')
        .filter(has_text=post["message"])
        .last
    )


async def exercise(mm, page, room_url, output):
    """Use a fresh lab_session guest page. Suppress browser/API payloads on failure."""
    stage = "setup"

    def log(step):
        nonlocal stage
        stage = step
        print(f"Newcomer {step}", flush=True)

    def passed(case, start):
        print(f"PASS {case} UI elapsed={monotonic() - start:.2f}s", flush=True)

    try:
        async with asyncio.timeout(90):
            log("setup private room fixtures")
            _require(page.url == "about:blank")
            search, notice, old, latest, waiting = await _seed(mm, room_url)
            page.set_default_timeout(5000)
            editor = page.locator("#create_post #post_textbox:visible")
            dialog = page.locator("#gc-workspace:visible")
            company = page.locator(
                "#global-header .gc-home:visible, button.gc-pocket:visible"
            ).first
            rhs = page.locator("#threadViewerScrollContainer:visible")
            replies = page.locator("#reply_textbox:visible").first
            channel = page.locator("#postListScrollContainer")

            async def at_room():
                await dialog.wait_for(state="hidden")
                await replies.wait_for(state="hidden")
                await editor.wait_for()
                _require(page.url == room_url and not await editor.input_value())
                await _row(channel, search).wait_for()
                await _row(channel, notice).wait_for()

            async def open_thread(parent):
                await walkthrough(page, touch=True)
                trigger = (
                    page.locator(f'[id$="{parent["id"]}"]')
                    .locator(
                        'button:visible, [class*="reply-count"]:visible, [id*="replyCount"]:visible'
                    )
                    .filter(has_text=re.compile(r"repl(?:y|ies)|返信", re.IGNORECASE))
                    .first
                )
                await trigger.wait_for()
                await trigger.tap()
                await replies.wait_for(timeout=8000)
                await _dismiss(page)
                # The thread header renders a root copy without the channel post ID.
                await rhs.get_by_text(parent["message"], exact=True).first.wait_for()

            async def close_thread():
                await page.locator(
                    '#rhsCloseButton:visible, #sidebar-right [aria-label="Close"]:visible, #sidebar-right [aria-label="Close thread"]:visible'
                ).first.tap()
                await at_room()

            async def home():
                await dialog.locator('[data-tab="home"]').tap()

            log("setup load observer channel")
            await page.goto(room_url, wait_until="domcontentloaded", timeout=15000)
            chooser = page.get_by_text(
                re.compile(r"^(view in browser|use browser|open in browser)$", re.IGNORECASE)
            ).first
            await editor.or_(chooser).first.wait_for(timeout=12000)
            if await chooser.is_visible():
                await chooser.tap()
            await editor.wait_for()
            await _dismiss(page)
            _require(
                await page.evaluate(
                    "innerWidth===820 && innerHeight===1180 && navigator.maxTouchPoints>0 && navigator.language==='en-US'"
                )
            )
            await at_room()
            # Collapsed threads do not populate activeCases until their bot replies load.
            log("setup load pending case and close thread")
            await observed(page, mm, output, "newcomer-start")
            await open_thread(notice)
            await _row(rhs, waiting).wait_for()
            await close_thread()

            start = monotonic()
            log("NE-01 Company > Who does what")
            await company.tap()
            _require(await dialog.get_attribute("lang") == "en")
            await dialog.locator('[data-go="structure"]').filter(has_text="Who does what").tap()
            _require(await dialog.locator(".gc-org li").count() == 5)
            qa = dialog.locator('.gc-org li[data-role="qa"] strong')
            await qa.scroll_into_view_if_needed()
            name = await qa.inner_text()
            _require(name.endswith(" · QA"))
            log("NE-01 Company > Skills > Search skills > Test the current baseline")
            await home()
            await dialog.locator('[data-go="skills"]').tap()
            field = dialog.get_by_placeholder("Search skills", exact=True)
            _require(not await field.input_value())
            await field.tap()
            await field.fill("baseline")
            card = dialog.locator('.gc-skill[data-id="baseline"]')
            await card.locator("summary").filter(has_text="Test the current baseline").tap()
            await (
                card.locator('.gc-member[data-role="qa"]')
                .filter(has_text=name.removesuffix(" · QA"))
                .wait_for()
            )
            await card.get_by_text(
                "Run checks against Git HEAD. Uncommitted changes are excluded.", exact=True
            ).wait_for()
            _require(not await dialog.locator("[data-insert]").count())
            await _shot(page, mm, output / "ne-01.png")
            await dialog.locator(".gc-dismiss").tap()
            await at_room()
            passed("NE-01", start)

            start = monotonic()
            log("NE-02 Search field > Replies > Latest update")
            await open_thread(search)
            first, last = _row(rhs, old), _row(rhs, latest)
            await first.wait_for()
            await last.scroll_into_view_if_needed()
            _require(
                await first.evaluate(
                    "(a,b) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)",
                    await last.element_handle(),
                )
            )
            _require(not await _row(rhs, waiting).count())
            await _shot(page, mm, output / "ne-02.png")
            log("NE-02 Close thread > Search field")
            await close_thread()
            passed("NE-02", start)

            start = monotonic()
            log("NE-03 Company > New request")
            await company.tap()
            await dialog.get_by_text(
                "The requester receives approvals and QA results by DM. Everyone in the room can follow the replies under the request.",
                exact=True,
            ).scroll_into_view_if_needed()
            await dialog.locator('[data-go="assign"]').filter(has_text="New request").tap()
            await dialog.get_by_text(
                "Only the registered requester can assign work.", exact=False
            ).wait_for()
            _require(not await dialog.locator("button.gc-person").count())
            log("NE-03 Company > Cases and approvals > Awaiting approval")
            await home()
            await dialog.locator('[data-go="cases"]').filter(has_text="Cases and approvals").tap()
            case = (
                dialog.locator(".gc-case")
                .filter(has_text="G-4203-0001")
                .filter(has_text=notice["message"])
            )
            await (
                case.locator('.gc-state[data-state="WAITING"]')
                .filter(has_text="Awaiting approval")
                .scroll_into_view_if_needed()
            )
            _require(
                await case.locator("a").get_attribute("href")
                == f"{mm.site}/labteam/pl/{waiting['id']}"
            )
            _require(not await case.locator("button").count())
            await _shot(page, mm, output / "ne-03.png")
            await dialog.locator(".gc-dismiss").tap()
            await at_room()
            log("NE-03 Room restored; stop permission not assessed")
            passed("NE-03", start)
    except Exception:  # noqa: BLE001 - redact all API and browser diagnostics at this boundary
        raise RuntimeError(f"Newcomer failed: {stage}") from None
