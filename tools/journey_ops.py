"""OP-01/02 and the local guide discovery part of OP-03, disposable lab only."""

import asyncio
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from time import monotonic

import httpx
from playwright.async_api import Error as BrowserError
from playwright.async_api import expect

from tools.journey_ui import enter_site, observed, walkthrough
from tools.lab_office_screen import _shot


def require(ok):
    if not ok:
        raise RuntimeError("ops_check")


async def exercise(mm, page, room_url, other_url, output):
    stage = "op_setup"

    async def api(path, *args, **kwargs):
        async with asyncio.timeout(6):
            return await mm.api(path, *args, **kwargs)

    async def run():
        nonlocal stage
        require(page.viewport_size == {"width": 1366, "height": 768})
        require(re.fullmatch(r"http://127\.0\.0\.1:\d+", mm.site))
        page.set_default_timeout(5000)
        page.set_default_navigation_timeout(12000)
        team = await api("/teams/name/labteam")
        channels = []
        for url in (room_url, other_url):
            require(re.fullmatch(re.escape(mm.site) + r"/labteam/channels/[a-z0-9_-]+", url))
            name = url.rsplit("/", 1)[1]
            room = await api(f"/teams/{team['id']}/channels/name/{name}")
            require(room["type"] == "P" and room["name"] == name and not room["delete_at"])
            channels.append(room["id"])
        require(channels[0] != channels[1])

        async def post_ids():
            ids = set()
            for channel in channels:
                posts = await api(f"/channels/{channel}/posts?per_page=100")
                require(len(posts["posts"]) < 100)
                ids.update(posts["posts"])
            return ids

        async def saved():
            return [
                json.loads(p["value"])
                for p in await api("/users/me/preferences")
                if p["category"] == "ghostco_plan" and p["user_id"] == mm.owner
            ]

        jst = timezone(timedelta(hours=9))
        now = datetime.now(jst)
        monday = (now + timedelta(days=(-now.weekday()) % 7)).replace(
            hour=8, minute=20, second=0, microsecond=0
        )
        mon = monday.date().isoformat()
        sun = (monday.date() - timedelta(days=1)).isoformat()
        night, morning, stock = "Night handoff 01", "Morning 01", "Stock check 02"
        memo = "PRIVATE-02"
        fixtures = []
        for title, start, end in (
            (night, sun + "T23:40", mon + "T08:15"),
            (morning, mon + "T08:30", mon + "T09:00"),
            (stock, mon + "T09:30", mon + "T10:00"),
        ):
            fixtures.append(
                {
                    "id": secrets.token_hex(8),
                    "title": title,
                    "kind": "task",
                    "role": "qa" if title == stock else "all",
                    "start": start,
                    "end": end,
                    "allDay": False,
                    "repeat": "none",
                    "note": memo if title == stock else "",
                    "deleted": False,
                    "revision": 1,
                }
            )
        existing = await saved()
        require(not any(p["title"] in (night, morning, stock) for p in existing))
        await api(
            f"/users/{mm.owner}/preferences",
            [
                {
                    "user_id": mm.owner,
                    "category": "ghostco_plan",
                    "name": p["id"],
                    "value": json.dumps(p),
                }
                for p in fixtures
            ],
            method="PUT",
        )

        async def verify_saved(revision):
            current = await saved()
            expected = [
                *existing,
                {**fixtures[0], "revision": revision, "deleted": revision == 2},
                *fixtures[1:],
            ]
            require(
                sorted(current, key=lambda p: p["id"]) == sorted(expected, key=lambda p: p["id"])
            )

        await verify_saved(1)
        # Only this disposable context uses a Monday morning browser clock.
        await page.clock.install(time=monday)
        await page.goto(room_url, wait_until="domcontentloaded")
        box = page.locator("#create_post #post_textbox")
        home = page.locator("#global-header .gc-home")
        dialog = page.locator("#gc-workspace[open]")
        planner = dialog.locator(".gc-planner")
        await enter_site(page, box)
        await observed(page, mm, output, "ops-start")
        await walkthrough(page)
        await home.wait_for(timeout=10000)
        require(page.url == room_url)

        async def open_section(key):
            await home.click()
            await dialog.locator(f'[data-go="{key}"]').click()

        def action(key):
            return planner.locator(f'[data-action="{key}"]')

        def row(title):
            return planner.locator(".gc-plan-row").filter(has_text=title)

        async def shot(name):
            await _shot(page, mm, output / f"{name}.png")

        date_clicks = 0

        async def days(active):
            nonlocal date_clicks
            await action("week").click()
            await action("today").click()
            for day, direction in ((sun, "previous"), (mon, "next")):
                await action(direction).click()
                chosen = planner.locator(f'[data-day="{day}"]')
                await chosen.click()
                await expect(chosen).to_have_attribute("aria-pressed", "true")
                date_clicks += 1
                require(await row(night).count() == int(active))
                if active:
                    await expect(row(night).locator("span")).to_have_text(
                        f"{sun} 23:40 – {mon} 08:15"
                    )
                require(await row(morning).count() == int(day == mon))
                if day == mon:
                    await expect(row(morning).locator("span")).to_have_text(f"{mon} 08:30 – 09:00")
                require(await dialog.evaluate("d=>d.scrollWidth<=d.clientWidth+1"))

        stage = "op_01_calendar"
        started = monotonic()
        await open_section("calendar")
        await days(True)
        end = (await row(night).locator("span").inner_text()).split(" – ")[1]
        start = (await row(morning).locator("span").inner_text()).split(" – ")[0]
        gap = (datetime.fromisoformat(start) - datetime.fromisoformat(end)).total_seconds() / 60
        require(gap == 15)
        await shot("op-01")
        stage = "op_01_cancel"
        await row(night).click()
        require(f"{sun} 23:40 – {mon} 08:15 JST" in await planner.inner_text())
        await action("cancel").click()
        await action("confirm-cancel").click()
        await expect(action("canceled")).to_have_attribute("aria-pressed", "true")
        await expect(row(night)).to_have_count(1)
        await verify_saved(2)
        await action("calendar").click()
        await days(False)
        stage = "op_01_restore"
        restore = monotonic()
        await action("schedule").click()
        if await action("canceled").get_attribute("aria-pressed") != "true":
            await action("canceled").click()
        await expect(row(night)).to_have_count(1)
        await row(night).click()
        await action("restore").click()
        await expect(action("canceled")).to_have_attribute("aria-pressed", "false")
        await verify_saved(3)
        restored = monotonic() - restore
        await page.reload(wait_until="domcontentloaded")
        await home.wait_for(timeout=12000)
        await open_section("calendar")
        await days(True)
        await action("schedule").click()
        await expect(row(night)).to_have_count(1)
        await expect(row(morning)).to_have_count(1)
        await shot("op-01-restored")
        await dialog.locator(".gc-dismiss").click()
        print(
            f"PASS OP-01 gap_minutes={gap:g} date_clicks={date_clicks} restore_s={restored:.3f} elapsed_s={monotonic() - started:.3f}",
            flush=True,
        )

        stage = "op_02_original"
        before = await post_ids()
        original = "Keep 02 / 3 boxes"
        draft = f"@qa {stock} starts on {mon} 09:30 JST."
        await expect(box).to_have_value("")
        await box.fill(original)
        await expect(box).to_have_value(original)

        async def prepare():
            await open_section("schedule")
            await planner.locator('input[type="search"]').fill(stock)
            await row(stock).click()
            await expect(planner.locator(".gc-memo")).to_have_text(memo)
            await expect(planner.locator(".gc-template")).to_have_text(draft)
            clicked = monotonic()
            await action("draft").click()
            return clicked

        switches = 0

        async def switch(url, value):
            nonlocal switches
            name = url.rsplit("/", 1)[1]
            await page.locator(
                f'#sidebarItem_{name}:visible, a[href="/labteam/channels/{name}"]:visible'
            ).first.click()
            await page.wait_for_url(url, timeout=7000)
            await expect(box).to_have_value(value)
            switches += 1

        started = monotonic()
        clicked = await prepare()
        await expect(dialog.locator(".gc-feedback")).to_contain_text(
            "The composer already contains a draft. Your text is unchanged."
        )
        refusal = monotonic() - clicked
        await expect(box).to_have_value(original)
        await shot("op-02-protected")
        await dialog.locator(".gc-dismiss").click()
        require(await post_ids() == before)
        stage = "op_02_other"
        await switch(other_url, "")
        await prepare()
        await dialog.wait_for(state="hidden")
        await expect(box).to_have_value(draft)
        require(await post_ids() == before)
        stage = "op_02_roundtrip"
        await switch(room_url, original)
        await switch(other_url, draft)
        await shot("op-02-draft")
        after = await post_ids()
        require(after == before)
        print(
            f"PASS OP-02 new_posts={len(after - before)} room_switches={switches} refusal_s={refusal:.3f} elapsed_s={monotonic() - started:.3f}",
            flush=True,
        )

        stage = "op_03_guide"
        started = monotonic()
        await open_section("settings")
        guide = dialog.get_by_role("link", name="Set up or revoke sharing")
        await guide.scroll_into_view_if_needed()
        await expect(guide).to_be_in_viewport()
        await expect(guide).to_have_attribute(
            "href",
            "https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/docs/browser.md",
        )
        await expect(dialog).to_contain_text(
            "Run ghostco panel on the computer that hosts the browser."
        )
        await expect(dialog).to_contain_text("Send !check in the same thread.")
        elapsed = monotonic() - started
        await shot("op-03-guide")
        await dialog.locator(".gc-dismiss").click()
        print(f"PASS OP-03 guide_only discovery_s={elapsed:.3f}", flush=True)

    try:
        async with asyncio.timeout(90):
            await run()
    except (
        AssertionError,
        BrowserError,
        RuntimeError,
        TimeoutError,
        httpx.HTTPError,
        ValueError,
        LookupError,
        TypeError,
    ):
        print("FAIL ops stage", stage, flush=True)
        raise RuntimeError(stage) from None
