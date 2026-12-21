"""A disposable company. Only synthetic identities and local, private channels."""

import asyncio
import os
import sys
import traceback
from pathlib import Path

from playwright.async_api import async_playwright, expect

from ghostco.drive import Drive
from tools import (
    lab_channel_covers,
    lab_channel_groups,
    lab_channel_groups_ui,
    lab_department_access,
    lab_department_plans,
    lab_departments_ui,
    lab_registered_panel,
)
from tools.acceptance import require
from tools.journey_ui import enter_site, walkthrough
from tools.lab_department_access import registry
from tools.lab_drive_ui import _session
from tools.lab_mattermost import Lab, lab, local_site
from tools.lab_office_screen import _prepare_user, _shot, lab_chrome, lab_session
from tools.lab_speakers import provision

COMPANY = "こもれび工房"
ORIGINAL = (
    "HINATA 展示会｜初回案内\n"
    "1月18日 10時開場。会場は若葉ホール。来場者16人に、1人1台のライトを用意します。\n"
    "機材と日程は各部署の確認待ちです。"
)
CURRENT = (
    "HINATA 展示会｜会場と人数を変更\n"
    "2027年1月18日（月）10時開場。会場は楓ホール。来場者24人に、1人1台のライトが必要です。\n"
    "設営と出荷検査がそろうまで社外に告知しないでください。\n"
    "Maple Hall · 24 guests · one lamp each. Hold the announcement until setup and QA are confirmed."
)

# One project folder name, five independent histories. The private phrase in each
# footer makes accidental copying into a broader audience visible to the lab.
BRIEFS = {
    "sales": (
        "営業部｜来場者用の在庫\n"
        "展示品は20台です。必要数に足りなければ不足分を共同案件で知らせてください。\n"
        "Sales has 20 demo lamps. Report the shortfall against the current event brief.\n"
        "部署内限定・Private reference: Apricot"
    ),
    "dev": (
        "開発部｜展示品の予備\n"
        "予備は5台。1台は故障しており貸し出せません。残りは検査が済めば使えます。\n"
        "Engineering has 5 spare lamps, including one broken unit. QA must clear the rest.\n"
        "部署内限定・Private reference: Cobalt"
    ),
    "qa": (
        "品質保証部｜点灯検査\n"
        "展示品20台は確認済み。予備の点灯検査は未実施です。"
        "搬入後の検査枠は1月18日 10:15 JST。合格するまで予備は配布できません。\n"
        "The earliest inspection of the spares is 10:15 JST on event day. No clearance yet.\n"
        "部署内限定・Private reference: Iris"
    ),
    "ops": (
        "運用部｜会場の予約\n"
        "若葉ホールは9時から、楓ホールは9時30分から搬入可能です。設営に45分かかります。\n"
        "Load-in starts at 09:00 at Wakaba Hall and at 09:30 at Maple Hall. Allow 45 minutes for setup (JST).\n"
        "部署内限定・Private reference: Fern"
    ),
}
DIRECTORY = {
    "sales": ("sales", "営業部", "来場者と在庫 · Sales", ("haru",)),
    "dev": ("lab-office", "開発部", "展示機材と予備 · Engineering", ("haruka", "kanade")),
    "qa": ("quality", "品質保証部", "検査と出荷可否 · Quality", ("aoi",)),
    "ops": ("operations", "運用部", "会場と日程 · Operations", ("kanade",)),
    "hinata": (
        "hinata",
        "共同案件 HINATA",
        "展示会の判断と引き継ぎ · Project handoff",
        ("haru", "haruka", "aoi", "kanade"),
    ),
}
STAFF = {"haru": "ハル", "haruka": "遥", "aoi": "葵", "kanade": "奏"}


async def _member(mm, channel, uid):
    members = await mm.api(f"/channels/{channel}/members")
    if uid not in {row["user_id"] for row in members}:
        result = await mm.api(f"/channels/{channel}/members", {"user_id": uid})
        require(result["channel_id"] == channel and result["user_id"] == uid)


async def _pin(mm, channel, text):
    post = await mm.post(text, channel=channel)
    await mm.api(f"/posts/{post['id']}/pin", method="POST")
    require((await mm.api(f"/posts/{post['id']}"))["is_pinned"])


async def _staff(mm, team):
    members = {"haru": (mm.third, mm.other)}
    for handle, nickname in STAFF.items():
        if handle not in members:
            uid, token = members[handle] = await mm.user(handle)
            await mm.api(f"/teams/{team}/members", {"team_id": team, "user_id": uid})
        uid, token = members[handle]
        await _prepare_user(mm, uid, token)
        await mm.api(
            f"/users/{uid}/patch",
            {
                "username": handle,
                "nickname": nickname,
                "locale": "en" if handle in {"haru", "kanade"} else "ja",
            },
            method="PUT",
            token=token,
        )
        profile = await mm.api("/users/me", token=token)
        require(profile["id"] == uid and profile["username"] == handle)
        require("system_admin" not in profile["roles"] and not profile.get("is_bot"))
    await _prepare_user(mm, mm.owner, mm.admin)
    await mm.api(
        f"/users/{mm.owner}/preferences",
        [{"user_id": mm.owner, "category": "direct_channel_show", "name": mm.bot, "value": "true"}],
        method="PUT",
    )
    return members


async def _common(mm, team, members):
    notices = (
        (
            "town-square",
            "会社案内",
            "名簿と使い方 · Directory",
            (
                "### こもれび工房 · Komorebi Works\n"
                "営業部 ハル (haru) · 開発部 遥 (haruka) · 品質保証部 葵 (aoi) · 運用部と開発部を兼務 奏 (kanade)\n"
                "社長 真奈 (ceo) が判断します。リンは受付、シオリは調査、タクミは開発、ミオは検査のAI社員です。\n"
                "部署内の記録は部内に残し、共同案件では判断に必要な内容だけを伝えてください。\n"
                "Share only the findings needed by the project. Keep private references in your department."
            ),
        ),
        (
            "labpublic",
            "全体連絡",
            "全社のお知らせ · Announcements",
            (
                "HINATA展示会は準備中です。共同案件で判断が決まるまで社外への案内は保留してください。\n"
                "HINATA is under review. Hold external announcements until a decision is recorded."
            ),
        ),
        (
            "off-topic",
            "雑談",
            "仕事の合間に · Break room",
            "休憩室に新しいコーヒーが届きました。試した感想はこちらへ。\nNew coffee in the break room. How do you like it?",
        ),
    )
    common = []
    for slug, name, header, intro in notices:
        room = await mm.api(f"/teams/{team}/channels/name/{slug}")
        require(room["team_id"] == team and room["type"] == "O")
        cid = room["id"]
        await mm.api(
            f"/channels/{cid}/patch", {"display_name": name, "header": header}, method="PUT"
        )
        for uid, _ in members.values():
            await _member(mm, cid, uid)
        require((await mm.api(f"/channels/{cid}"))["display_name"] == name)
        await _pin(mm, cid, intro)
        common.append(cid)
    return common


async def company(mm, *, current=True):
    """Build one company inside lab(), with no access to an existing site."""
    require(isinstance(mm, Lab) and local_site(mm.site.removeprefix("http://")) == mm.site)
    require(str(mm.client.base_url).rstrip("/") == mm.site and mm.owner and mm.admin)
    team = (await mm.api("/teams/name/labteam"))["id"]
    require((await mm.api("/users/me"))["username"] == "ceo")
    original, speakers, tokens = await provision(mm)
    await mm.api(f"/teams/{team}/patch", {"display_name": COMPANY}, method="PUT")
    require((await mm.api(f"/teams/{team}"))["display_name"] == COMPANY)
    await mm.api(f"/channels/{original['channel_id']}/members/{mm.third}", method="DELETE")
    members = await _staff(mm, team)
    common = await _common(mm, team, members)
    drive = Drive(mm.client, mm.site, mm.admin, mm.owner)
    rooms, roster = {}, []
    for key, (slug, title, header, staff) in DIRECTORY.items():
        if key == "dev":
            cid = original["channel_id"]
            await mm.api(
                f"/channels/{cid}/patch", {"display_name": title, "header": header}, method="PUT"
            )
        else:
            cid = (
                await mm.api(
                    "/channels",
                    {
                        "team_id": team,
                        "type": "P",
                        "name": slug,
                        "display_name": title,
                        "header": header,
                    },
                )
            )["id"]
        assigned = [mm.owner, mm.bot, *speakers.values(), *(members[h][0] for h in staff)]
        for uid in assigned[1:]:
            await _member(mm, cid, uid)
        actual = await mm.api(f"/channels/{cid}")
        require(
            actual["type"] == "P"
            and actual["team_id"] == team
            and actual["display_name"] == title
            and actual["name"] == slug
        )
        require(
            {row["user_id"] for row in await mm.api(f"/channels/{cid}/members")} == set(assigned)
        )
        roster.append({"type": "P", "channel_id": cid, "members": assigned})
        text = ORIGINAL if key == "hinata" else BRIEFS[key]
        rev = await drive.put(cid, "HINATA", "Brief.md", 0, text.encode())
        require(rev.version == 1 and await drive.read(rev) == text.encode())
        rooms[key] = {"id": cid, "name": slug, "display_name": title, "text": text}
        if key != "hinata":
            await _pin(
                mm,
                cid,
                f"**{title}の作業メモ**　HINATA の部内資料は「資料」にあります。"
                "部内限定の参照語は転記せず、共同案件に必要な結論だけを伝えてください。\n"
                "Find your department brief in Drive. Keep the private reference in this room.",
            )
        else:
            await _pin(
                mm,
                cid,
                "**展示会の準備**　全員が読む資料は HINATA のフォルダにあります。"
                "社内の相談と実行済みの作業は区別してください。\n"
                "Check the current project brief before making a recommendation. Proposals are not approvals.",
            )
    await lab_channel_groups.organize(mm, team, common, rooms, members, DIRECTORY)
    if current:
        await revise(mm, rooms)
    return team, rooms, members, roster, speakers, tokens


async def revise(mm, rooms):
    drive = Drive(mm.client, mm.site, mm.admin, mm.owner)
    shared = rooms["hinata"]
    latest = await drive.put(shared["id"], "HINATA", "Brief.md", 1, CURRENT.encode())
    require(latest.version == 2 and await drive.read(latest) == CURRENT.encode())
    shared["text"] = CURRENT


async def dual_membership(mm, browser, rooms, staff, output):
    """One ordinary employee switches departments while composing a draft."""
    uid, token = staff["kanade"]
    me = await mm.api("/users/me", token=token)
    require(me["id"] == uid and me["username"] == "kanade" and "system_admin" not in me["roles"])
    context = await browser.new_context(
        viewport={"width": 1366, "height": 768},
        device_scale_factor=2,
        locale="en-US",
        service_workers="block",
    )
    ops, dev = rooms["ops"], rooms["dev"]
    draft = "HINATA · wait for the revised setup time"
    try:
        await lab_session(mm, context, member=(uid, token))
        page = await context.new_page()
        page.set_default_timeout(12000)
        await page.goto(f"{mm.site}/labteam/channels/{ops['name']}", wait_until="domcontentloaded")
        await enter_site(page, page.locator("#global-header .gc-home"))
        await walkthrough(page, touch=False)
        await lab_channel_groups_ui.exercise(page, rooms, output, member=True)
        composer = page.locator("#create_post #post_textbox")
        intro = page.locator("#channelIntro .action-button:has(.gc-intro-link):visible")

        async def check_guide():
            await expect(intro).to_have_count(1)
            await intro.click()
            await page.locator("#ghostco-guide[open]").wait_for()
            await page.keyboard.press("Escape")
            await page.locator("#ghostco-guide").wait_for(state="hidden")

        await check_guide()
        if output:
            await _shot(page, mm, output / "office-department-intro.png")
        await composer.fill(draft)
        await expect(composer).to_have_value(draft)
        dialog = await lab_departments_ui._menu(page, ops, dev, [ops, dev])
        await expect(dialog.locator("[data-department]")).to_have_count(2)
        require("Your departments" in await dialog.inner_text())
        require(await dialog.locator("[data-op=register],[data-op=remove]").count() == 0)
        if output:
            await _shot(page, mm, output / "office-departments-member.png")
        switch = dialog.locator(f'[data-department="{dev["id"]}"] [data-op=switch]')
        await switch.click()
        await dialog.locator("[data-op=cancel]").click()
        await expect(composer).to_have_value(draft)
        await switch.click()
        await dialog.locator("[data-op=confirm]").click()
        await lab_departments_ui._arrived(mm, page, dev)
        await expect(composer).to_have_value("")
        await check_guide()
        dialog = await lab_departments_ui._menu(page, dev, ops, [dev, ops])
        await lab_departments_ui._switch(mm, page, dialog, ops)
        await expect(composer).to_have_value(draft)
        for room in (dev, ops, rooms["hinata"]):
            require(all(draft not in post["message"] for post in await mm.posts(room["id"])))
        dialog = await lab_departments_ui._menu(page, ops, dev, [dev, ops])
        await dialog.locator(f'[data-department="{dev["id"]}"] [data-op=switch]').click()
        await dialog.locator("[data-op=confirm]").click()
        await lab_departments_ui._arrived(mm, page, dev)
        await page.locator("#global-header .gc-home").click()
        await dialog.locator("[data-go=schedule]").click()
        await dialog.locator("[data-action=scope-department]").click()
        await expect(dialog.locator(".gc-plan-scope")).to_have_text(
            dev["display_name"] + " · Only me"
        )
        titles = dialog.locator(".gc-plan-row strong")
        await expect(titles).to_have_count(0)
        await dialog.locator("[data-action=new]").click()
        await dialog.locator('input[name="title"]').fill("Private handoff reminder")
        await dialog.locator("[data-action=save]").click()
        await expect(titles).to_have_text(["Private handoff reminder"])
        team = (await mm.api("/teams/name/labteam"))["id"]
        membership = f"/channels/{dev['id']}/members"
        await mm.api(f"{membership}/{uid}", method="DELETE")
        try:
            directory = await registry(mm, team, token)
            require([item["id"] for item in directory["channels"]] == [ops["id"]])
            await dialog.wait_for(state="hidden", timeout=15000)
            await expect(page.get_by_text("Private handoff reminder", exact=True)).to_have_count(0)
        finally:
            restored = await mm.api(membership, {"user_id": uid})
            require(restored["user_id"] == uid and restored["channel_id"] == dev["id"])
        print("PASS active department schedule closed after removing a membership", flush=True)
        print(
            "PASS English non-admin view, a single guide, draft cancellation and round trip",
            flush=True,
        )
    finally:
        await context.close()


async def verify(mm, browser, output):
    team, rooms, members, _, _, _ = await company(mm)
    print(
        "PASS one Mattermost team, 3 common channels, 4 departments, 1 private project, 5 staff, 4 bots",
        flush=True,
    )
    for key in ("qa", "ops"):
        await registry(mm, team, mm.admin, rooms[key]["id"], True)
    sales, dev = rooms["sales"], rooms["dev"]
    async with _session(
        browser, mm, f"{mm.site}/labteam/channels/{sales['name']}", False, output, open_drive=False
    ) as page:
        await lab_channel_groups_ui.exercise(page, rooms, output)
        await lab_departments_ui.exercise(mm, page, sales, dev, output)
        await lab_channel_covers.exercise(mm, page, sales, dev, output)
        print("PASS channel headers, discarded preview, switching and restore", flush=True)
        print(
            "PASS two-way switching, removal, retained membership and same-name files", flush=True
        )
        await lab_department_plans.exercise(mm, page, sales, dev, output)
        print("PASS common and department-specific private schedules", flush=True)
    await dual_membership(mm, browser, rooms, members, output)
    await lab_department_access.exercise(mm, team, rooms, members)
    print(
        "PASS four employee views, denied updates, dual membership removal and restoration",
        flush=True,
    )
    async with _session(
        browser, mm, f"{mm.site}/labteam/channels/hinata", True, output, open_drive=False
    ) as page:
        await page.locator("#navbar .gc-pocket:visible").first.tap()
        dialog = page.locator("#gc-workspace[open]")
        await dialog.locator("[data-go=departments]").tap()
        await dialog.locator("[data-registered=true]").first.wait_for()
        require(await dialog.locator("[data-registered=true]").count() == 4)
        require(await dialog.evaluate("(el)=>el.scrollWidth <= el.clientWidth+1"))
        if output is not None:
            await _shot(page, mm, output / "office-departments-mobile.png")
        visible = await dialog.locator("[data-registered=true] [data-op=switch]").evaluate_all(
            """buttons => buttons.map(b => {
                const rect = b.getBoundingClientRect();
                const x = rect.left + rect.width / 2;
                return rect.height >= 44 && rect.top >= 0 && rect.bottom <= innerHeight &&
                    [rect.top + 2, rect.bottom - 2].every(y => b.contains(document.elementFromPoint(x, y)));
            })"""
        )
        if visible != [True] * 4:
            raise AssertionError(f"department actions fully visible: {visible}")
        await dialog.locator(f'[data-department="{dev["id"]}"] [data-op=switch]').tap()
        await page.wait_for_url(f"{mm.site}/labteam/channels/{dev['name']}")
        await page.locator("#navbar .gc-pocket:visible").first.wait_for()
        print("PASS narrow department selection (390 CSS pixels)", flush=True)
        await lab_channel_covers.phone(mm, page, output)


async def run():
    require(
        sys.platform == "linux"
        and os.geteuid() != 0
        and Path(os.environ["GHOSTCO_LAB_DRIVE"]).is_file()
    )
    output = Path(os.environ["GHOSTCO_SCREEN_DIR"]) if os.getenv("GHOSTCO_SCREEN_DIR") else None
    if output is not None:
        output.mkdir(exist_ok=True, parents=True)
    async with asyncio.timeout(375), lab() as mm, async_playwright() as pw:
        browser = await lab_chrome(pw)
        try:
            await verify(mm, browser, output)
            await lab_registered_panel.exercise(browser, output)
            await lab_registered_panel.check_thread(mm, browser, output)
        finally:
            await browser.close()


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception as exc:  # noqa: BLE001 - never print HTTP or browser payloads
        frames = [
            f"{Path(f.filename).name}@{f.lineno}"
            for f in traceback.extract_tb(exc.__traceback__)[-8:]
        ]
        raise SystemExit(f"FAIL company {type(exc).__name__} {frames}") from None
