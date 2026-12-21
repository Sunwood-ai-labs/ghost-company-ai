"""Exercise department registration and room-scoped Drive in a disposable Lab."""

import asyncio
import hashlib
import re

from ghostco.plugin import ID
from tools.acceptance import require
from tools.lab_mattermost import Lab, local_site
from tools.lab_office_screen import _shot


def _room(mm, dept):
    return f"{mm.site}/labteam/channels/{dept['name']}"


async def _check_room(mm, dept, team_id):
    room = await mm.api(f"/channels/{dept['id']}")
    require(room["team_id"] == team_id and room["id"] == dept["id"])
    require(room["type"] == "P" and room["delete_at"] == 0)
    require(room["name"] == dept["name"] and room["display_name"] == dept["display_name"])


def _selector(dept):
    return f'[data-department="{dept["id"]}"]'


async def _menu(page, current, other, registered):
    await page.locator("#global-header .gc-home").click()
    dialog = page.locator("#gc-workspace[open]")
    await dialog.locator("[data-go=departments]").click()
    for dept in (current, other):
        active = str(dept is current).lower()
        saved = str(dept in registered).lower()
        row = dialog.locator(_selector(dept) + f"[data-current={active}][data-registered={saved}]")
        await row.wait_for()
        require(dept["display_name"] in await row.inner_text())
    return dialog


async def _register(dialog, dept):
    selector = _selector(dept)
    await dialog.locator(selector + "[data-registered=false] [data-op=register]").click()
    await dialog.locator(selector + "[data-registered=true]").wait_for()


async def _switch(mm, page, dialog, target):
    await dialog.locator(_selector(target) + " [data-op=switch]").click()
    await _arrived(mm, page, target)


async def _arrived(mm, page, dept):
    await page.wait_for_url(_room(mm, dept))
    path = f"/labteam/channels/{dept['name']}"
    await page.locator(f'#SidebarContainer .SidebarChannel.active a[href="{path}"]').wait_for()


async def _close(page):
    await page.keyboard.press("Escape")
    await page.locator("#gc-workspace[open]").wait_for(state="hidden")


def _latest(rows, dept):
    require(all(row["channel"] == dept["id"] for row in rows))
    matches = [row for row in rows if row["case"] == "HINATA" and row["name"] == "Brief.md"]
    latest = max(matches, key=lambda row: row["version"])
    require(latest["digest"] == hashlib.sha256(dept["text"].encode("utf-8")).hexdigest())
    return latest


async def _drive(mm, page, dept, other, shot=None):
    require(page.url == _room(mm, dept))
    endpoint = f"{mm.site}/plugins/{ID}/drive/{dept['id']}"
    async with page.expect_response(endpoint) as pending:
        await page.locator("#global-header [data-gc-drive-open]:visible").first.click()
    response = await pending.value
    require(response.ok and response.request.method == "GET")
    latest = _latest(await response.json(), dept)
    library = page.locator("section.gc-library:visible")
    folder = library.locator(".gc-drive-results section").filter(
        has=page.locator("h4", has_text=re.compile("^HINATA$"))
    )
    document = folder.locator("button[data-drive=document]").filter(
        has=page.locator("strong", has_text=re.compile(r"^Brief\.md$"))
    )
    async with page.expect_response(f"{endpoint}/{latest['id']}") as pending:
        await document.click()
    content = await pending.value
    require(content.ok and await content.body() == dept["text"].encode("utf-8"))
    preview = library.locator("pre[data-drive=preview]:visible")
    await preview.wait_for()
    require(await library.locator("[data-drive=version]").input_value() == str(latest["version"]))
    require(await preview.text_content() == dept["text"])
    require(other["text"] not in await library.text_content())
    if shot is not None:
        await preview.scroll_into_view_if_needed()
        await _shot(page, mm, shot)
    await _close(page)
    return latest["id"]


async def exercise(mm, page, first, second, output):
    """Fail with a fixed stage label so driver errors cannot print fixture or user details."""
    stage = "preflight"
    try:
        async with asyncio.timeout(120):
            require(isinstance(mm, Lab) and local_site(mm.site.removeprefix("http://")) == mm.site)
            require(str(mm.client.base_url).rstrip("/") == mm.site and page.url == _room(mm, first))
            both = (first, second)
            for key in ("id", "name", "text", "display_name"):
                require(first[key] != second[key])
            for dept in both:
                require(re.fullmatch("[a-z0-9_-]+", dept["name"]) is not None)
                require(re.fullmatch("[a-z0-9]{26}", dept["id"]) is not None)
                require(bool(dept["text"]) and bool(dept["display_name"]))
            user = await mm.api("/users/me")
            require(user["id"] == mm.owner and user["username"] == "ceo")
            require("system_admin" in user["roles"].split())
            require(
                await page.evaluate("""async () => {
                const response = await fetch('/api/v4/users/me');
                return response.ok && (await response.json()).id;
            }""")
                == mm.owner
            )
            team = await mm.api("/teams/name/labteam")
            require(team["name"] == "labteam" and team["display_name"] == "こもれび工房")
            for dept in both:
                await _check_room(mm, dept, team["id"])
            await _arrived(mm, page, first)

            stage = "register"
            dialog = await _menu(page, first, second, ())
            for dept in both:
                await _register(dialog, dept)
            await _close(page)
            stage = "first reload"
            await page.reload(wait_until="domcontentloaded")
            dialog = await _menu(page, first, second, both)
            if output is not None:
                await _shot(page, mm, output / "office-departments.png")
            await _close(page)
            stage = "first drive"
            first_id = await _drive(
                mm, page, first, second, output / "office-department-sales.png" if output else None
            )

            stage = "switch to second"
            dialog = await _menu(page, first, second, both)
            await _switch(mm, page, dialog, second)
            stage = "second drive"
            second_id = await _drive(
                mm,
                page,
                second,
                first,
                output / "office-department-development.png" if output else None,
            )
            require(first_id != second_id)
            stage = "second reload"
            await page.reload(wait_until="domcontentloaded")
            dialog = await _menu(page, second, first, both)
            stage = "remove second"
            row = dialog.locator(_selector(second))
            await row.locator("[data-op=remove]").click()
            await row.locator("[data-op=cancel]").click()
            await dialog.locator(
                _selector(second) + "[data-registered=true] [data-op=remove]"
            ).click()
            await row.locator("[data-op=confirm]").click()
            await row.locator("[data-op=register]").wait_for()
            await _close(page)
            await page.reload(wait_until="domcontentloaded")
            stage = "retained second room"
            await _menu(page, second, first, (first,))
            await _close(page)
            await _check_room(mm, second, team["id"])
            require(await _drive(mm, page, second, first) == second_id)

            stage = "return to first"
            dialog = await _menu(page, second, first, (first,))
            await _switch(mm, page, dialog, first)
            await _menu(page, first, second, (first,))
            await _close(page)
            await _check_room(mm, first, team["id"])
            require(await _drive(mm, page, first, second) == first_id)

            stage = "restore second"
            dialog = await _menu(page, first, second, (first,))
            await _register(dialog, second)
            await _close(page)
            await page.reload(wait_until="domcontentloaded")
            await _menu(page, first, second, both)
            await _close(page)
            await _arrived(mm, page, first)
    except Exception:  # noqa: BLE001 - redact driver, API and fixture details at the boundary
        raise RuntimeError(f"department UI check failed at {stage}") from None
