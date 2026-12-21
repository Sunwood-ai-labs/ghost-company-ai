"""Personal and department schedules in a fresh, disposable Mattermost lab."""

import asyncio
import json
import re

from playwright.async_api import expect

from ghostco.plugin import ID
from tools.acceptance import require
from tools.lab_department_access import registry
from tools.lab_mattermost import Lab, local_site
from tools.lab_office_screen import _shot


async def _saved(mm):
    result = {}
    for pref in await mm.api("/users/me/preferences"):
        category = pref["category"]
        if category != "ghostco_plan" and not category.startswith("gcdept"):
            continue
        plan = json.loads(pref["value"])
        require(pref["user_id"] == mm.owner and plan["id"] == pref["name"])
        require(category not in result and plan["revision"] == 1 and not plan["deleted"])
        result[category] = plan
    return result


async def exercise(mm, page, first, second, output):
    stage = "preflight"
    try:
        async with asyncio.timeout(110):
            require(isinstance(mm, Lab) and local_site(mm.site.removeprefix("http://")) == mm.site)
            require(str(mm.client.base_url).rstrip("/") == mm.site)
            user = await mm.api("/users/me")
            require(user["id"] == mm.owner and user["username"] == "ceo")
            team = await mm.api("/teams/name/labteam")
            require(first["id"] != second["id"])
            for room in (first, second):
                require(re.fullmatch("[a-z0-9_-]+", room["name"]) is not None)
                actual = await mm.api(f"/teams/{team['id']}/channels/name/{room['name']}")
                require(actual["type"] == "P" and not actual["delete_at"])
                require(all(actual[k] == room[k] for k in ("id", "name", "display_name")))
            require(not await _saved(mm))

            common, sales, design = "全社ミーティング", "HINATA 営業メモ", "HINATA 設計レビュー"
            dialog = page.locator("#gc-workspace[open]")
            planner = dialog.locator(".gc-planner")
            titles = planner.locator(".gc-plan-row strong")
            box = page.locator("#create_post #post_textbox")

            def action(key):
                return planner.locator(f'[data-action="{key}"]')

            async def check(room, title):
                scope = "department" if room else "common"
                await expect(action(f"scope-{scope}")).to_have_attribute("aria-pressed", "true")
                if room:
                    await expect(planner.locator(".gc-plan-scope")).to_have_text(
                        room["display_name"] + " · 自分だけ"
                    )
                await expect(titles).to_have_text([title] if title else [])

            async def visit(room, title, *, registered=True):
                url = f"{mm.site}/labteam/channels/{room['name']}"
                await page.goto(url, wait_until="domcontentloaded", timeout=15000)
                await box.wait_for(timeout=12000)
                require(page.url == url and not await box.input_value())
                await page.locator("#global-header .gc-home").click()
                schedule = dialog.locator("[data-go=schedule]")
                if registered:
                    await schedule.click()
                    await check(None, title)
                    return
                endpoint = f"{mm.site}/plugins/{ID}/departments/{team['id']}"
                async with page.expect_response(endpoint, timeout=10000) as pending:
                    await schedule.click()
                response = await pending.value
                require(response.ok)
                rows = (await response.json())["channels"]
                require([r["registered"] for r in rows if r["id"] == room["id"]] == [False])
                await expect(titles).to_have_text([title])
                # Allow the planner's async registry callback to paint before testing absence.
                await page.evaluate(
                    "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
                )
                await expect(action("scope-department")).to_have_count(0)
                await expect(planner.locator(".gc-plan-scope")).to_have_count(0)

            async def add(room, title):
                await action("new").click()
                await planner.locator('input[name="title"]').fill(title)
                await action("save").click()
                await check(room, title)

            async def close():
                await page.keyboard.press("Escape")
                await dialog.wait_for(state="hidden")
                require(not await box.input_value())

            stage = "personal"
            await visit(first, None)
            await add(None, common)
            personal = await _saved(mm)
            require(
                set(personal) == {"ghostco_plan"} and personal["ghostco_plan"]["title"] == common
            )

            stage = "first department"
            await action("scope-department").click()
            await check(first, None)
            await add(first, sales)
            await action("scope-common").click()
            await check(None, common)
            await close()

            stage = "second department"
            await visit(second, common)
            await action("scope-department").click()
            await check(second, None)
            await add(second, design)
            await close()

            stage = "before unregister"
            saved = await _saved(mm)
            require(saved["ghostco_plan"] == personal["ghostco_plan"])
            before = await registry(mm, team["id"], mm.admin)
            flags = {row["id"]: row["registered"] for row in before["channels"]}
            require(before["can_manage"] and flags[first["id"]] and flags[second["id"]])
            try:
                stage = "unregistered department"
                await registry(mm, team["id"], mm.admin, first["id"], False)
                await visit(first, common, registered=False)
                require(await _saved(mm) == saved)
                await close()
            finally:
                await registry(mm, team["id"], mm.admin, first["id"], True)

            stage = "return to first"
            after = await registry(mm, team["id"], mm.admin)
            require({row["id"]: row["registered"] for row in after["channels"]} == flags)
            await visit(first, common)
            await action("scope-department").click()
            await check(first, sales)
            require(await _saved(mm) == saved)
            require(
                {category: plan["title"] for category, plan in saved.items()}
                == {
                    "ghostco_plan": common,
                    "gcdept" + first["id"]: sales,
                    "gcdept" + second["id"]: design,
                }
            )
            if output is not None:
                stage = "capture"
                await expect(titles).to_be_in_viewport()
                await expect(planner.locator(".gc-plan-scope")).to_be_in_viewport()
                await _shot(page, mm, output / "office-department-plans.png")
            stage = "private detail"
            await titles.click()
            await action("edit").wait_for()
            require(await action("draft").count() == 0)
            await close()
    except Exception:  # noqa: BLE001 - keep driver and API details out of lab logs
        raise RuntimeError(f"department plans check failed at {stage}") from None
