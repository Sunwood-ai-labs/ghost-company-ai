"""Capture existing office posts in the disposable Mattermost lab only."""

import asyncio
import json
import os
import re
from contextlib import suppress
from itertools import pairwise
from pathlib import Path

from playwright.async_api import Error as BrowserError
from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

from ghostco.avatars import badges
from tools.drive_evidence import record
from tools.lab_accessibility import exercise as check_keyboard


class _Failure(RuntimeError):
    pass


async def _posts(mm, channel, root, speakers):
    if not (
        re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}", mm.site)
        and str(mm.client.base_url).rstrip("/") == mm.site
        and (channel == mm.group if not speakers else re.fullmatch("[a-z0-9]{26}", channel))
        and re.fullmatch("[a-z0-9]{26}", root)
        and mm.admin
    ):
        raise _Failure("office_target")
    owner = await mm.api("/users/me")
    if owner["id"] != mm.owner or owner["username"] != "ceo":
        raise _Failure("office_owner")
    meta = await mm.api(f"/channels/{channel}")
    if not speakers and (meta["id"] != channel or meta["type"] != "G"):
        raise _Failure("office_group_type")
    if speakers:
        members = await mm.api(f"/channels/{channel}/members")
        if (
            set(speakers) != {"Research", "Dev", "QA"}
            or meta["type"] != "P"
            or meta["id"] != channel
            or meta["name"] != "lab-office"
            or {row["user_id"] for row in members}
            != {mm.owner, mm.bot, mm.third, *speakers.values()}
        ):
            raise _Failure("office_speakers")
    posts = (await mm.api(f"/posts/{root}/thread"))["posts"]
    parent = posts[root]
    if (
        parent["channel_id"] != channel
        or parent["user_id"] != mm.owner
        or parent["root_id"]
        or "待機時間" not in parent["message"]
    ):
        raise _Failure("office_parent")
    replies = sorted(
        (
            p
            for p in posts.values()
            if p["channel_id"] == channel
            and p["root_id"] == root
            and p["user_id"] in {mm.bot, *speakers.values()}
            and not p["delete_at"]
        ),
        key=lambda p: p["create_at"],
    )
    targets = [(root, "待機時間")]
    actors = {"シオリ（調査）": "Research", "タクミ（開発）": "Dev", "ミオ（QA）": "QA"}
    for word in (
        "シオリ（調査）",
        "タクミ（開発）",
        "タクミの承認待ち",
        "ミオ（QA）",
        "ミオの承認待ち",
        "完了",
    ):
        match = next(
            (
                p
                for p in (replies[-1:] if word == "完了" else replies)
                if p["user_id"] == speakers.get(actors.get(word), mm.bot)
                and word in p["message"]
                and not (word == "完了" and "未完了" in p["message"])
            ),
            None,
        )
        if (
            not match
            or not re.fullmatch("[a-z0-9]{26}", match["id"])
            or any(previous == match["id"] for previous, _ in targets)
        ):
            raise _Failure("office_reply")
        targets.append((match["id"], word))
    await _prepare_user(mm, mm.owner, mm.admin)
    await _prepare_user(mm, mm.third, mm.other)
    return targets


async def _prepare_user(mm, uid, token):
    await mm.api(f"/users/{uid}/patch", {"locale": "ja"}, method="PUT", token=token)
    await mm.api(
        f"/users/{uid}/preferences",
        [
            {"user_id": uid, "category": category, "name": name, "value": value}
            for category, name, value in (
                ("tutorial_step", uid, "999"),
                ("onboarding_task_list", "show", "false"),
                ("display_settings", "collapsed_reply_threads", "on"),
            )
        ],
        method="PUT",
        token=token,
    )


# Measure the actual glyphs against the viewport and nested scroll/clip boundaries.
_MEASURE = """
(el, word) => {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let range;
    for (let i=0; i<1500; ++i) {
        const n = walker.nextNode();
        if (!n) break;
        const start = n.data.indexOf(word);
        if (start < 0) continue;
        range = new Range();
        range.setStart(n, start);
        range.setEnd(n, start + word.length);
        if (range.getBoundingClientRect().width) break;
        range = null;
    }
    if (!range) return [0,0,0,0];
    const node = range.startContainer.parentElement;
    // A long report may be taller than the thread viewport.
    for (let a=node, i=0; a && i<60; a=a.parentElement, ++i) {
        if (!/^(auto|scroll)$/.test(getComputedStyle(a).overflowY)) continue;
        const box=a.getBoundingClientRect(), glyph=range.getBoundingClientRect();
        if (glyph.top < box.top || glyph.bottom > box.bottom)
            a.scrollBy({top:glyph.y+glyph.height/2-box.y-box.height/2,behavior:"instant"});
    }
    let left=0, top=0, right=innerWidth, bottom=innerHeight, overflow=0;
    for (let a=node, i=0; a && i<60; a=a.parentElement, ++i) {
        const b=a.getBoundingClientRect(), style=getComputedStyle(a);
        if (style.overflowX !== 'visible') {
            left=Math.max(left,b.left);
            right=Math.min(right,b.right);
        }
        if (style.overflowY !== 'visible') {
            top=Math.max(top,b.top);
            bottom=Math.min(bottom,b.bottom);
        }
        if (a===el || el.contains(a))
            overflow=Math.max(overflow,a.scrollWidth-a.clientWidth);
    }
    const visible = [...range.getClientRects()].every(b => {
        const hit=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);
        return b.left>=left-1 && b.right<=right+1 && b.top>=top-1 &&
            b.bottom<=bottom+1 && node.contains(hit);
    });
    return [+visible,parseFloat(getComputedStyle(node).fontSize),overflow,
            Math.max(0,document.documentElement.scrollWidth-innerWidth)];
}
"""


async def _shot(page, mm, path):
    if not page.url.startswith(mm.site + "/"):
        raise _Failure("office_origin")
    body = await page.locator("body").inner_text(timeout=2000)
    if any(s and s in body for s in (mm.admin, mm.token, mm.other)) or re.search(
        r"\S+@\S+\.\w+|Bearer\s+\S+", body, re.IGNORECASE
    ):
        raise _Failure("office_sensitive")
    if re.search(
        r"(?:プレビューモード|preview\s+mode)\s*[:：]\s*(?:電子メール|email)"
        r"|システムコンソールでサイト\s*URL|site\s*URL.{0,50}system console",
        body,
        re.IGNORECASE,
    ):
        raise _Failure("office_setup_notice")
    await page.screenshot(path=path, timeout=7000, scale="device")


async def _theme(page, mm, path):
    # The lab loads the actual Web App plugin. Never inject the CSS from the test.
    surfaces = await page.evaluate("""async () => {
        const result = [];
        for (const node of document.querySelectorAll('#postListScrollContainer, #threadViewerScrollContainer')) {
            const bg = getComputedStyle(node).backgroundImage;
            const uri = bg.match(/data:image\\/png;base64,[A-Za-z0-9+/=]+/);
            const img = new Image();
            if (uri) { img.src = uri[0]; await img.decode(); }
            result.push([node.id, node.clientWidth, img.naturalWidth, img.naturalHeight]);
        }
        return result;
    }""")
    print(
        f"Theme {path.stem} dpr={await page.evaluate('devicePixelRatio')} surfaces={surfaces}",
        flush=True,
    )
    if {item[0] for item in surfaces if item[1]} != {
        "threadViewerScrollContainer",
        "postListScrollContainer",
    } or any(row[2:] != [1254, 1254] for row in surfaces if row[1]):
        raise _Failure("office_wallpaper")
    icon = page.locator(
        ".gc-thread-help:visible" if path.stem == "office-mobile" else "#ghostco-guide-icon:visible"
    ).first
    if not await icon.is_visible():
        print(
            "Theme controls",
            await page.evaluate("""() => [
            !!document.getElementById('ghostco-guide'), !!window.React,
            [...document.querySelectorAll('#rhsContainer button, .sidebar--right button')]
                .slice(0,7).map(n => [n.id.slice(0,24),n.parentElement.className.slice(0,50)]),
        ]"""),
            flush=True,
        )
        raise _Failure("office_menu_control")
    await icon.click()
    menu = page.locator("#ghostco-guide:visible")
    await menu.wait_for()
    if "!models set single" not in await menu.inner_text():
        raise _Failure("office_coordinator_guide")
    links = await menu.locator("a").evaluate_all("""links => links.map(a => [
        a.href.startsWith('https://github.com/Sunwood-ai-labs/ghost-company-ai/'),
        a.target === '_blank' && a.rel.includes('noreferrer'),
        a.getBoundingClientRect().height >= 44])""")
    if len(links) != 6 or not all(all(row) for row in links):
        raise _Failure("office_guide_links")
    if await menu.evaluate("el => el.scrollWidth > el.clientWidth+1"):
        raise _Failure("office_guide_overflow")
    await _shot(page, mm, path.with_stem(path.stem + "-menu"))
    box = menu.get_by_role("checkbox")
    await box.uncheck()
    if not await page.evaluate("document.getElementById('ghostco-wallpaper').disabled"):
        raise _Failure("office_guide_off")
    await _shot(page, mm, path.with_stem(path.stem + "-toggle"))
    await box.check()
    await page.keyboard.press("Escape")
    await menu.wait_for(state="hidden")
    await icon.click()
    await menu.get_by_role("button", name="閉じる").click()
    await menu.wait_for(state="hidden")
    if await page.evaluate("document.getElementById('ghostco-wallpaper').disabled"):
        raise _Failure("office_guide_on")
    print("PASS guide links=6 toggle=ok escape=ok", flush=True)


async def _palettes(page, mm, path):
    phone = path.stem == "office-mobile"
    if phone:
        await page.locator("#sbrSearchFormContainer .gc-pocket").tap()
        await page.locator('#gc-workspace button[data-tab="palette"]').tap()
    else:
        await page.locator("#global-header .gc-palette").click()
    dialog = page.locator("#gc-workspace[open]")
    if (
        await dialog.locator(".gc-color-option").count() != 5
        or await dialog.locator(".gc-color-option").first.get_attribute("data-swatch") != "pastel"
        or await dialog.locator('.gc-color-option[aria-pressed="true"]').get_attribute(
            "data-swatch"
        )
        != "pastel"
    ):
        raise _Failure("office_palette_options")
    control = "#sbrSearchFormContainer" if phone else "#global-header"
    target = page.locator(control)
    await _shot(page, mm, path.with_stem(path.stem + "-colors"))
    values = []
    for key, color in [
        ("mint", "rgb(35, 98, 91)"),
        ("apricot", "rgb(145, 70, 51)"),
        ("native", None),
        ("violet", "rgb(71, 74, 151)"),
        ("pastel", "rgb(254, 247, 237)"),
    ]:
        option = dialog.locator(f'button[data-swatch="{key}"]')
        await option.click()
        actual = await target.evaluate("el=>getComputedStyle(el).backgroundColor")
        values.append(actual)
        if (
            color
            and actual != color
            or await option.get_attribute("aria-pressed") != "true"
            or await dialog.locator('[data-swatch][aria-pressed="true"]').count() != 1
            or "保存しました" not in await dialog.locator("[role=status]").inner_text()
            or await dialog.evaluate("n=>n.scrollWidth>n.clientWidth+1")
            or await page.locator("html").evaluate("n=>n.classList.contains('gc-tinted')")
            != (key != "native")
        ):
            print(f"Palette check {key} {actual}", flush=True)
            raise _Failure("office_palette")
        if key in ("mint", "apricot", "native", "violet"):
            await dialog.locator(".gc-dismiss").click()
            await _shot(page, mm, path.with_stem(path.stem + "-" + key))
            if phone:
                await page.locator("#sbrSearchFormContainer .gc-pocket").tap()
                await page.locator('#gc-workspace button[data-tab="palette"]').tap()
            else:
                await page.locator("#global-header .gc-palette").click()
            if (
                await dialog.locator("[data-swatch][aria-pressed=true]").get_attribute(
                    "data-swatch"
                )
                != key
            ):
                raise _Failure("office_palette_reopen")
    if len(set(values)) != 5 or await page.evaluate(
        "document.getElementById('ghostco-wallpaper').disabled"
    ):
        raise _Failure("office_palette_independence")
    await dialog.locator('[data-swatch="mint"]').click()
    await dialog.locator(".gc-dismiss").click()
    print(f"PASS {path.stem} all five palettes {values}", flush=True)


async def _brand(page, mm, path, *, private_channel):
    values = await page.evaluate("""async () => {
        const active = document.documentElement.classList.contains("gc-channel-art");
        const intro = document.querySelector("#channelIntro");
        const header = document.querySelector("#channel-header .channel-header__title");
        const icon = document.querySelector('.post--system .post__img .icon:has(svg[viewBox="0 0 500 500"])');
        const icons = [...document.querySelectorAll('link[rel="icon"][sizes]')];
        const painted = el => !!el && getComputedStyle(el,"::before").backgroundImage.includes("data:image/");
        const badges = icons.map(el => el.dataset.gcBadge || (el.getAttribute("href")||"").slice(-28).replace(/[a-f0-9]{8,}/gi,"_"));
        const svg = document.querySelector('.post--system svg');
        const channelArt = intro && getComputedStyle(intro,"::before");
        const title = document.querySelector("#channelHeaderTitle");
        const area = title?.getBoundingClientRect();
        return [active, !!intro, painted(intro), painted(header),
            !!icon && getComputedStyle(icon).backgroundImage.includes("data:image/"),
            badges, svg?.getAttribute("viewBox"),svg?.parentElement.className?.toString().slice(0,44),
            channelArt?.width, channelArt?.height, area?.width || 0,
            [...document.querySelectorAll("#channelIntro svg")].map(s => s.parentElement.className?.toString().slice(0,44)).slice(0,3)];
    }""")
    print(f"Brand {path.stem} {values}", flush=True)
    if (
        not values[0]
        or not values[5]
        or not all(b in ("default", "unread", "mentions") for b in values[5])
    ):
        raise _Failure("office_system_identity")
    await _shot(page, mm, path.with_stem(path.stem + "-identity"))
    # A group DM has no channel membership post. Always exercise the icon in
    # the private channel and in any group DM that actually contains its SVG.
    if not values[2] or not values[3] or values[10] < 12:
        raise _Failure("office_brand_layout")
    if (private_channel or values[6] == "0 0 500 500") and not values[4]:
        raise _Failure("office_membership_avatar")
    size = await page.evaluate("""async () => {
        const art = getComputedStyle(document.querySelector("#channelIntro"),"::before");
        const el = new Image();
        el.src = art.backgroundImage.slice(5,-2);
        await el.decode();
        const tablet = document.createElement("canvas");
        tablet.width=90; tablet.height=30;
        const ctx = tablet.getContext("2d");
        ctx.drawImage(el,0,0,90,30);
        const alpha = ctx.getImageData(0,0,90,30).data.filter((v,i) => i%4 === 3 && v<4);
        return [el.naturalWidth, el.naturalHeight, Math.round(100*alpha.length/2700),
          Math.round(parseFloat(art.width)), Math.round(parseFloat(art.height))];
    }""")
    print("Channel art", path.stem, size, flush=True)
    if (
        size[:2] != [2172, 724]
        or not 20 < size[2] < 65
        or size[3] < 280
        or abs(size[3] - 3 * size[4]) > 2
    ):
        raise _Failure("office_transparent_art")
    if path.stem == "office-desktop":
        colors = await page.evaluate("""() => {
            const style = s => {const n=document.querySelector(s);return n?getComputedStyle(n):{};};
            return [style("#SidebarContainer").backgroundColor,
             style("#global-header .gc-wordmark").color,
             style("#global-header #searchFormContainer").color,
             style("#SidebarContainer .SidebarChannel.active .SidebarLink").color,
             style("#SidebarContainer .sidebarHeaderContainer").color];
        }""")
        print("Pastel", colors, flush=True)
        if (
            colors[0] != "rgb(240, 235, 255)"
            or not all(colors)
            or "rgb(255, 255, 255)" in colors[1:]
        ):
            raise _Failure("office_soft_colors")


async def _choose_skill(dialog):
    await dialog.locator('[data-go="skills"]').click()
    await dialog.locator(".gc-filters select").select_option("dev")
    if await dialog.locator(".gc-skill").count() != 3:
        raise _Failure("office_skill_role")
    await dialog.locator(".gc-filters input").fill("入力チェック")
    if await dialog.locator(".gc-skill").count() != 1:
        raise _Failure("office_skill_search")
    await dialog.locator(".gc-skill summary").click()
    ref = await dialog.locator(".gc-skill a").get_attribute("href")
    if not ref or not ref.startswith("https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/"):
        raise _Failure("office_skill_source")


async def _model_examples(dialog, example):
    marks = dialog.locator('details[data-command="!models"] p strong.gc-chat-command')
    if await marks.all_text_contents() != ["!models", example] or not await marks.evaluate_all(
        """items => items.every(el => {
            const css = getComputedStyle(el);
            return !el.closest('button, a, summary, [role=button], [role=link]') &&
                el.getClientRects().length && css.userSelect !== "none" &&
                Number(css.fontWeight) >= 600 && css.backgroundColor !== "rgba(0, 0, 0, 0)";
        })"""
    ):
        raise _Failure("office_model_command_examples")


async def _ready_desk(dialog, *, guest=False):
    # Wait for the owner lookup, then check the actual final controls and permissions.
    await dialog.locator('.gc-body[aria-busy="true"]').wait_for(state="hidden", timeout=9000)
    controls = dialog.locator("details[data-command]")
    await controls.first.wait_for(state="visible", timeout=3500)
    cases = await dialog.locator('[data-private="case"]').count()
    commands = await controls.evaluate_all("rows=>rows.map(row=>row.dataset.command)")
    expected = [
        "!models",
        "!ghost",
        "!consult",
        "!repo",
        "!usage",
        "!identity",
        "!memory",
        "!skill",
        "!rule",
        "!tools",
    ]
    if sorted(commands) != sorted(expected) or cases != int(not guest):
        raise _Failure("office_owner_menu_scope")


async def _repository_guide(dialog, lang):
    item = dialog.locator('details[data-command="!repo"]')
    toggle = item.locator("summary")
    await toggle.press("Enter")
    suffix = "repositories.ja.md" if lang == "ja" else "repositories.md"
    text = await item.inner_text()
    if (
        "!repo list" not in text
        or "!repo link NAME issue 12 pr 15" not in text
        or await item.locator("a").get_attribute("href")
        != f"https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/docs/{suffix}"
        or await dialog.evaluate("e=>e.scrollWidth>e.clientWidth+1")
    ):
        raise _Failure("office_repository_guide")
    await toggle.press("Enter")


async def _company(page, mm, path, dialog, guest):
    if await dialog.locator("[data-go]").count() < 6:
        raise _Failure("office_directory")
    if not guest:
        await _shot(page, mm, path.with_stem(path.stem + "-home"))
    await dialog.locator('[data-go="desk"]').click()
    await _ready_desk(dialog, guest=guest)
    await _repository_guide(dialog, "ja")
    if "本人用ツール" not in await dialog.inner_text():
        raise _Failure("office_owner_menu_scope")
    models = dialog.locator('details[data-command="!models"] summary')
    await models.focus()
    await page.keyboard.press("Enter")
    if "!models set dev" not in await dialog.inner_text() or await dialog.evaluate(
        "e=>e.scrollWidth>e.clientWidth+1"
    ):
        raise _Failure("office_runtimes_ja")
    await _model_examples(dialog, "!models set dev 登録名")
    if not guest:
        await _shot(page, mm, path.with_stem(path.stem + "-runtimes"))
    await page.keyboard.press("Enter")
    usage = dialog.locator('details[data-command="!usage"] summary')
    await usage.focus()
    await page.keyboard.press("Enter")
    if "実測トークン" not in await dialog.inner_text() or await dialog.evaluate(
        "e=>e.scrollWidth>e.clientWidth+1"
    ):
        raise _Failure("office_owner_menu_keyboard")
    if not guest:
        await _shot(page, mm, path.with_stem(path.stem + "-desk"))
    await dialog.locator('[data-tab="home"]').click()
    await dialog.locator('[data-go="structure"]').click()
    if (
        await dialog.locator(".gc-org li").count() != 5
        or "社長（人間）" not in await dialog.inner_text()
    ):
        raise _Failure("office_roles")
    pictures = await dialog.locator(".gc-org img.gc-portrait").evaluate_all("""async icons => {
        await Promise.all(icons.map(im => im.decode()));
        return [icons.length,new Set(icons.map(im=>im.src)).size,
            icons.every(im=>im.naturalWidth === 128 && im.getBoundingClientRect().width >= 35)];
    }""")
    ceo = dialog.locator('.gc-org li[data-role="ceo"] img.gc-portrait')
    if (
        pictures != [5, 5, True]
        or await ceo.count() != 1
        or await ceo.get_attribute("src") != badges()["ceo"]
    ):
        raise _Failure("office_teammate_portraits")
    if not guest:
        await _shot(page, mm, path.with_stem(path.stem + "-roles"))
    await dialog.locator('[data-tab="home"]').click()
    await _choose_skill(dialog)
    if guest and await dialog.locator("[data-insert]").count():
        raise _Failure("office_guest_skill")
    if await dialog.evaluate("e=>e.scrollWidth>e.clientWidth+1"):
        raise _Failure("office_skill_clipped")
    if not guest:
        await _shot(page, mm, path.with_stem(path.stem + "-skills"))
    for key, marker in (
        ("settings", "ghostco panel"),
        ("development", "マイルストーン"),
        ("assign", "チームに依頼"),
        ("palette", "パステル"),
    ):
        await dialog.locator('[data-tab="home"]').click()
        await dialog.locator(f'[data-go="{key}"]').click()
        if marker not in await dialog.inner_text():
            raise _Failure("office_directory_link_" + key)
    await dialog.locator('[data-tab="home"]').click()
    print(
        f"PASS {path.stem} directory, settings, roadmap, participant access and skills", flush=True
    )


async def _plans(page, mm, path, dialog, guest):
    """Exercise personal plans in fresh sessions for the CEO at two widths and the observer."""
    mobile = path.stem == "office-mobile"
    planner = dialog.locator(".gc-planner")

    def button(action):
        return planner.locator(f'[data-action="{action}"]')

    async def change(action):
        await button(action).click(timeout=3000)
        await planner.locator(".gc-plan-nav").wait_for(timeout=4800)
        if "確認できません" in await dialog.locator(".gc-feedback").inner_text():
            raise _Failure("office_save_failed")

    async def check_width():
        if await dialog.evaluate("d=>d.scrollWidth>d.clientWidth+1"):
            raise _Failure("office_plan_overflow")

    async def saved():
        plans = [
            json.loads(row["value"])
            for row in await mm.api("/users/me/preferences")
            if row["category"] == "ghostco_plan" and row["user_id"] == mm.owner
        ]
        if len(plans) != 1:
            raise _Failure("office_plan_count")
        return plans[0]

    title = "ログイン画面の確認"
    note = "社長用のメモ"
    await dialog.locator('[data-go="schedule"]').click()
    await planner.locator(".gc-plan-list").wait_for(timeout=5000)
    if guest:
        if await button("details").count() or title in await dialog.inner_text():
            raise _Failure("office_plan_leak")
        await dialog.locator('[data-tab="home"]').click()
        print("PASS observer has a separate schedule", flush=True)
        return
    if not mobile:
        await button("new").click()
        form = planner.locator("form")
        await form.locator('[name="title"]').fill(title)
        await form.locator('[name="role"]').select_option("qa")
        await form.locator('[name="repeat"]').focus()
        await page.keyboard.press("Tab")
        if not await form.evaluate("""f => {
            const note = f.elements.namedItem('note');
            return document.activeElement === note &&
                [note, f.querySelector('[data-action=save]')].every(el => {
                    const r = el.getBoundingClientRect();
                    return [r.top + 2, r.bottom - 2].every(y =>
                        document.elementFromPoint(r.x + r.width/2, y) === el);
                });
        }"""):
            raise _Failure("office_plan_hidden_field")
        await form.locator('[name="note"]').fill(note)
        await check_width()
        await change("save")
        first = await saved()
        if first["revision"] != 1 or first["title"] != title:
            raise _Failure("office_plan_new")
        await button("details").click()
        await button("edit").click()
        await form.locator('[name="repeat"]').select_option("weekly")
        await change("save")
        await button("details").click()
        await change("postpone")
        moved = await saved()
        if moved["start"] <= first["start"] or moved["repeat"] != "weekly":
            raise _Failure("office_plan_move")
        await button("details").click()
        await button("cancel").click()
        await change("confirm-cancel")
        if not (await saved())["deleted"]:
            raise _Failure("office_plan_cancel")
        await button("details").click()
        await change("restore")
        print("PASS created, edited, moved, canceled and restored a personal plan", flush=True)
    plan = await saved()
    if plan["deleted"] or plan["revision"] != 5 or plan["note"] != note:
        raise _Failure("office_plan_restore")
    query = planner.locator('input[type="search"]')
    await query.fill("該当なし")
    if await button("details").count():
        raise _Failure("office_plan_filter")
    await query.fill("ログイン")
    await button("details").filter(has_text=title).wait_for(timeout=3000)
    await query.fill("")
    await check_width()
    await _shot(page, mm, path.with_stem(path.stem + "-schedule"))
    await button("details").click()
    if note not in await planner.inner_text():
        raise _Failure("office_plan_memo")
    if mobile:
        if await button("draft").count():
            raise _Failure("office_plan_wrong_composer")
    elif note in await planner.locator(".gc-template").inner_text():
        raise _Failure("office_plan_memo_in_request")
    await button("back").click()
    await dialog.locator('[data-tab="home"]').click()
    await dialog.locator('[data-go="calendar"]').click()
    await button("month").wait_for(timeout=4800)
    for key, count in (("year", 12), ("day", 0), ("week", 7), ("month", 42)):
        await button(key).click()
        if await button("choose-month" if key == "year" else "date").count() != count:
            raise _Failure("office_plan_" + key)
        await check_width()
    chosen = planner.locator(f'[data-day="{plan["start"][:10]}"]')
    await chosen.click(timeout=3000)
    selected_plan = button("details").filter(has_text=title)
    await selected_plan.wait_for(timeout=3000)
    if not await selected_plan.evaluate("""row => {
        const card=row.getBoundingClientRect();
        const panel=row.closest("dialog");
        const bottom=Math.min(panel.getBoundingClientRect().bottom, innerHeight);
        const top=panel.querySelector(".gc-tabs").getBoundingClientRect().bottom;
        return card.top >= top && card.bottom <= bottom + 1;
    }"""):
        raise _Failure("office_plan_clipped_after_selection")
    if not await chosen.evaluate("el => el === document.activeElement"):
        raise _Failure("office_plan_date_focus")
    await check_width()
    await _shot(page, mm, path.with_stem(path.stem + "-calendar"))
    if not mobile:
        await button("details").click()
        await button("draft").click()
        await dialog.wait_for(state="hidden", timeout=3000)
        box = page.locator("#create_post #post_textbox")
        draft = await box.input_value()
        if not draft.startswith("@ミオ ") or title not in draft or note in draft:
            raise _Failure("office_plan_draft")
        await box.fill("")
        await page.locator("#global-header .gc-home").click()
    else:
        await dialog.locator('[data-tab="home"]').click()
    print(f"PASS {path.stem} schedule, four calendar views and correct draft access", flush=True)


async def _workspace(page, mm, targets, path):
    phone = path.stem == "office-mobile"
    guest = path.stem == "office-guest"
    dialog = page.locator("#gc-workspace:visible")
    nav = page.locator("#global-header .gc-bar")
    if phone:
        action = page.locator("#sbrSearchFormContainer button.gc-pocket:visible")
        details = await page.evaluate("""()=> {
            const n = document.getElementById('sbrSearchBox');
            const b=document.querySelector('#sbrSearchFormContainer button.gc-pocket');
            if(!n || !b)return null;
            return [Math.round(n.getBoundingClientRect().width), Math.round(n.getBoundingClientRect().right-b.getBoundingClientRect().left),
                    getComputedStyle(n,'::placeholder').color, !!n.placeholder,
                    n.tagName, n.parentElement.parentElement.className.slice(0,40)];
        }""")
        print("Phone search", details, flush=True)
        if not details or details[0] < 106 or details[1] > 1 or not details[3]:
            raise _Failure("office_phone_search")
        try:
            access = await check_keyboard(page)
        except AssertionError as exc:
            raise _Failure(str(exc)) from None
        print("PASS keyboard", access["width"], "tabs=5 restored=1 named=1", flush=True)
        await action.tap(timeout=3000)
    else:
        geometry = await page.evaluate("""() => {
            const els = ['.gc-wordmark', '#searchFormContainer', '.gc-bar .gc-home', '.gc-bar .gc-assign',
                '.gc-bar .gc-cases', '.gc-bar .gc-help', '#RightControlsContainer > button:last-child']
                .map(s=>document.querySelector('#global-header ' + s));
            return els.map(el => {
                if (!el) return null;
                const r=el.getBoundingClientRect();
                return [Math.round(r.x),Math.round(r.right),Math.round(r.y+r.height/2),
                    el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))];
            });
        }""")
        print(f"Header {path.stem} {geometry}", flush=True)
        first = geometry[:5]
        if (
            not all(r and r[3] and r[1] > r[0] and abs(r[2] - first[0][2]) < 5 for r in first)
            or not all(a[1] <= b[0] + 1 for a, b in pairwise(first))
            or not await page.locator("#global-header .gc-brand-icon").first.evaluate(
                "img => img.naturalWidth > 0"
            )
            or await page.locator("#global-header").evaluate(
                "n => getComputedStyle(n).backgroundColor"
            )
            != "rgb(254, 247, 237)"
        ):
            raise _Failure("office_header")
        await nav.locator(".gc-home").click()
    await dialog.wait_for()
    await _header_clear(page, path)
    if not guest:
        await _switch_language(dialog, "ja", "en")
        if "Skills" not in await dialog.inner_text():
            raise _Failure("office_translate_home")
        await _switch_language(dialog, "en", "ja")
    await _company(page, mm, path, dialog, guest)
    room = (await mm.api(f"/posts/{targets[0][0]}"))["channel_id"]
    ids = {p["id"] for p in await mm.posts(room)}
    await _plans(page, mm, path, dialog, guest)
    if ids != {p["id"] for p in await mm.posts(room)}:
        raise _Failure("office_plan_sent")
    await dialog.locator('[data-go="cases"]').click()
    case = dialog.locator(".gc-case").filter(has_text="待機時間").first
    await case.wait_for(timeout=3000)
    if (
        not await case.locator('.gc-state[data-state="DONE"]').count()
        or not re.search(r"G-[A-F0-9]{4}-[A-F0-9]{4}", await case.inner_text())
        or await case.locator("a").get_attribute("href") != f"{mm.site}/labteam/pl/{targets[-1][0]}"
        or await case.locator(".gc-primary").count() != (0 if guest else 1)
        or await dialog.evaluate("n=>n.scrollWidth>n.clientWidth+1")
    ):
        raise _Failure("office_cases")
    await _shot(page, mm, path.with_stem(path.stem + "-cases"))
    await dialog.locator('[data-tab="assign"]').click()
    people = dialog.locator(".gc-person")
    if (
        await people.count() != 4
        or await dialog.locator("button.gc-person").count() != (0 if guest else 4)
        or await dialog.evaluate("n=>n.scrollWidth>n.clientWidth+1")
    ):
        raise _Failure("office_assign")
    await _shot(page, mm, path.with_stem(path.stem + "-assign"))
    await dialog.locator('[data-tab="help"]').click()
    await page.locator("#ghostco-guide[open]").wait_for()
    await page.keyboard.press("Escape")
    await page.locator("#ghostco-guide[open]").wait_for(state="hidden")
    print(f"PASS {path.stem} case link, requester actions, four assignments and guide", flush=True)
    if guest or phone:
        return
    box = page.locator("#create_post #post_textbox")
    draft = "待機時間を確認して"
    channel = (await mm.api(f"/posts/{targets[0][0]}"))["channel_id"]
    before = {p["id"] for p in await mm.posts(channel)}
    await box.fill(draft)
    await nav.locator(".gc-home").click()
    await _choose_skill(dialog)
    await dialog.locator('[data-insert="validation"]').click()
    if (
        await box.input_value() != draft
        or "入力済み" not in await dialog.locator(".gc-feedback").inner_text()
    ):
        raise _Failure("office_overwritten_draft")
    await dialog.locator(".gc-dismiss").click()
    await box.fill("")
    await nav.locator(".gc-home").click()
    await _choose_skill(dialog)
    await dialog.locator('[data-insert="validation"]').click()
    await dialog.wait_for(state="hidden")
    value = await box.input_value()
    if not value.startswith("@タクミ 【入力欄】") or "QA" not in value:
        raise _Failure("office_wrong_skill_draft")
    await _shot(page, mm, path.with_stem(path.stem + "-skill-draft"))
    await box.fill(draft)
    await nav.locator(".gc-assign").click()
    await dialog.locator('button[data-role="research"]').click()
    if await dialog.is_visible():
        print(
            "Draft response", (await dialog.locator(".gc-feedback").inner_text())[:60], flush=True
        )
        raise _Failure("office_insert")
    await page.wait_for_function(
        "s=>document.getElementById('post_textbox').value===s", arg="@シオリ " + draft, timeout=2500
    )
    await _shot(page, mm, path.with_stem(path.stem + "-draft"))
    await nav.locator(".gc-assign").click()
    await dialog.locator('button[data-role="qa"]').click()
    if (
        not await dialog.is_visible()
        or "すでに" not in await dialog.locator(".gc-feedback").inner_text()
        or await box.input_value() != "@シオリ " + draft
    ):
        raise _Failure("office_draft_preservation")
    await dialog.locator(".gc-dismiss").click()
    await box.fill("")
    await nav.locator(".gc-assign").click()
    await dialog.locator('button[data-role="all"]').click()
    await page.wait_for_function(
        "document.getElementById('post_textbox').value==='@みんな '", timeout=2500
    )
    await box.fill("")
    if before != {p["id"] for p in await mm.posts(channel)}:
        raise _Failure("office_unasked_post")
    print("PASS assignments preserve drafts, reject a second recipient, no post sent", flush=True)
    product = page.locator('#global-header button[aria-controls="product-switcher-menu"]')
    await product.click()
    await page.locator("#product_switch_menu[aria-expanded=true]").wait_for(timeout=2500)
    await page.locator("#product-switcher-menu-dropdown:visible").wait_for(timeout=2500)
    await _shot(page, mm, path.with_stem(path.stem + "-products"))
    await product.click()
    await page.locator("#product_switch_menu[aria-expanded=false]").wait_for(timeout=2500)
    print("PASS logo toggles original product menu", flush=True)
    await page.locator("#global-header #searchFormContainer").click()
    await page.wait_for_function(
        """() => document.activeElement.matches('input,textarea,[contenteditable="true"]') &&
        !['post_textbox','reply_textbox'].includes(document.activeElement.id)""",
        timeout=3200,
    )
    await page.locator("input[role=searchbox]:visible").first.fill("待機時間")
    await _shot(page, mm, path.with_stem(path.stem + "-search"))
    await page.locator("input[role=searchbox]:visible").first.fill("")
    await page.keyboard.press("Escape")
    print("PASS native product menu and search still open", flush=True)
    intro = page.locator("#channelIntro .action-button:has(.gc-intro-link):visible").first
    if await intro.is_visible():
        values = await page.evaluate("""()=> Array.from(document.querySelectorAll(
            "#channelIntro .action-button:has(.gc-intro-link), #introTextInvite"
        )).map(b=>{
            const rect=b.getBoundingClientRect(), css=getComputedStyle(b);
            const r=new Range();r.selectNodeContents(b);
            const text=r.getBoundingClientRect();
            return [Math.round(rect.width), Math.round(text.width),
                    Math.round(rect.height),Math.round(text.height),css.color,css.backgroundColor];
        })""")
        print("Intro geometry", values, flush=True)
        if any(
            width < text_width or height < text_height or fg == bg
            for width, text_width, height, text_height, fg, bg in values
        ):
            raise _Failure("office_intro_clipped")
        await intro.click()
        await page.locator("#ghostco-guide[open]").wait_for()
        await page.keyboard.press("Escape")
        print("PASS room intro opens the guide", flush=True)


async def _private_link(page, mm, targets, path):
    notice = targets[-1][0]
    entry = page.locator(f'[id$="{notice}"] .gc-private-open:visible').last
    await entry.wait_for()
    if await page.locator("#threadViewerScrollContainer .gc-private-open:visible").count() != 1:
        raise _Failure("office_repeated_action")
    box = await entry.bounding_box()
    if not box or box["height"] < 44 or box["width"] < 44:
        raise _Failure("office_button_size")
    reviews = [
        p
        for p in await mm.posts()
        if p["user_id"] == mm.bot
        and p["props"].get("ghostco_root") == targets[0][0]
        and "変更と検査　1/" in p["message"]
    ]
    if len(reviews) != 1:
        raise _Failure("office_review_missing")
    reply = reviews[0]
    expected = f"{mm.site}/labteam/pl/{reply['id']}"
    async with page.expect_request(expected, timeout=10000):
        if path.stem == "office-mobile":
            await entry.tap()
        else:
            await entry.focus()
            await page.keyboard.press("Enter")
    node = (
        page.locator(f'#threadViewerScrollContainer [id$="{reply["id"]}"]')
        .filter(has_text="変更と検査")
        .last
    )
    await node.wait_for(timeout=14500)
    await node.scroll_into_view_if_needed()
    expand = (
        page.locator(f'#threadViewerScrollContainer [id$="{reply["id"]}"]')
        .get_by_text("さらに表示", exact=True)
        .last
    )
    if await expand.is_visible():
        await expand.click()
        await expand.wait_for(state="hidden")
    await node.scroll_into_view_if_needed()
    body = await node.inner_text()
    layout = await node.evaluate("""element => {
        const blocks = Array.from(element.querySelectorAll("pre, code"));
        // A long Mattermost post may be visually collapsed even when the DOM contains the commands.
        const clipped = [];
        for (let n=element, i=0; n && i<8 && n.id!=="threadViewerScrollContainer"; ++i,n=n.parentElement) {
            if (getComputedStyle(n).overflowY === "hidden" && n.scrollHeight>n.clientHeight+4 && n.clientHeight)
                clipped.push(n.clientHeight);
        }
        return [blocks.length, Math.max(0, ...blocks.filter(n => n.clientWidth).map(n => n.scrollWidth-n.clientWidth)),
            !!element.parentElement.querySelector(".gc-private-marker"), document.documentElement.scrollWidth-innerWidth, clipped];
    }""")
    print(f"Review layout {path.stem}: {layout}", flush=True)
    if (
        "合格" not in body
        or reply["props"].get("ghostco_kind") != "review"
        or layout[0]
        or layout[4]
        or any(
            token in body
            for token in ("!adopt ", "!approve ", "!reject ", mm.admin, mm.other, mm.token)
        )
    ):
        raise _Failure("office_private_contents")
    if (
        not page.url.startswith(mm.site + "/")
        or await page.locator(".gc-private-open:visible").count()
    ):
        raise _Failure("office_private_target")
    await node.screenshot(path=path.with_stem(path.stem + "-review"), scale="device", timeout=7500)
    if not layout[2] or max(layout[1], layout[3]) > 2:
        raise _Failure("office_review_wrap")
    source = await record(mm, reply)
    if "!adopt " not in source or "合格" not in source:
        raise _Failure("office_review_document")
    ref = json.loads(reply["props"]["ghostco_drive"])[0]
    button = page.locator(
        f'#threadViewerScrollContainer [id$="{reply["id"]}"] button[data-gc-file]:visible'
    ).first
    await button.wait_for(timeout=5000)
    box = await button.bounding_box()
    if (
        await button.get_attribute("data-gc-file") != ref["id"]
        or "資料を開く" not in await button.inner_text()
        or not box
        or min(box["width"], box["height"]) < 44
    ):
        raise _Failure("office_review_button")
    if path.stem == "office-mobile":
        await button.tap()
    else:
        await button.focus()
        await page.keyboard.press("Enter")
    library = page.locator("section.gc-library:visible")
    preview = library.locator('pre[data-drive="preview"]')
    await preview.wait_for(timeout=8000)
    if (
        await preview.inner_text() != source
        or await library.locator("h3").inner_text() != ref["name"]
        or await library.locator('[data-drive="version"]').input_value() != str(ref["version"])
    ):
        raise _Failure("office_review_mismatch")
    await page.keyboard.press("Escape")
    await library.wait_for(state="hidden")
    print(f"PASS {path.stem} room to exact DM reply and private diff revision", flush=True)


async def _diagram_sample(mm):
    # A third participant in the temporary group. No coordinator credentials or instructions.
    post = await mm.post(
        "## リリースの確認\n**担当の流れ** と部品の接続を確認します。\n\n"
        "| 担当 | 役割 |\n| --- | --- |\n| シオリ | 調査 |\n| ミオ | 検査 |\n\n"
        "```mermaid\nflowchart TD\nA[シオリの調査] --> B[タクミの修正]\nB --> C[ミオの検査]\n```\n\n"
        "```sysml\npackage Office {\n  part def Sensor;\n  part def Controller;\n"
        "  part sensor : Sensor;\n  part control : Controller;\n  connect sensor to control;\n}\n```",
        channel=mm.group,
        token=mm.other,
    )
    if post["user_id"] != mm.third or post["channel_id"] != mm.group:
        raise _Failure("unexpected_figure_channel")
    return post["id"]


async def _figures(page, mm, target, path):
    policy_hits = []
    page.on(
        "console", lambda m: policy_hits.append(1) if "Content Security Policy" in m.text else None
    )
    try:
        await _render_figures(page, mm, target, path)
    except (BrowserError, TimeoutError, _Failure):
        with suppress(Exception):
            print(
                "Diagram diagnostics",
                path.stem,
                len(policy_hits),
                await page.evaluate("""() => [
                document.body.innerText.includes("リリースの確認"),
                ...[".gc-rich", ".gc-figure", ".gc-figure iframe", ".gc-figure [role=status]",
                    ".gc-bar", ".post-message__text pre", ".gc-rich strong"].map(s=>document.querySelectorAll(s).length),
                Array.from(document.querySelectorAll(".gc-figure iframe")).map(f=>f.offsetHeight),
            ]"""),
                flush=True,
            )
            await _shot(page, mm, path.with_stem(path.stem + "-diagram-error"))
        raise


async def _render_figures(page, mm, target, path):
    english = path.stem.endswith("-en")
    response = await page.goto(
        f"{mm.site}/labteam/pl/{target}", wait_until="domcontentloaded", timeout=15000
    )
    policy = (await response.header_value("content-security-policy")) or ""
    print(
        "Diagram policy",
        bool(policy),
        "script-src" in policy,
        "'unsafe-inline'" in policy,
        flush=True,
    )
    block = page.locator(".gc-rich").filter(has_text="リリースの確認").first
    await block.wait_for(timeout=15000)
    print("Diagram post formatted", flush=True)
    if not await block.locator("strong").count() or await block.locator("tbody tr").count() != 2:
        raise _Failure("office_formatted_answer")
    for lang, expected in (("mermaid", "ミオの検査"), ("sysml", "Sensor")):
        figure = block.locator(f'figure[data-language="{lang}"]')
        svg = figure.frame_locator("iframe").locator("svg").first
        print("Diagram checking", lang, flush=True)
        await svg.wait_for(timeout=11500)
        if not await svg.evaluate(
            "s=>s.getBoundingClientRect().right <= document.documentElement.clientWidth+1"
        ):
            raise _Failure("office_figure_clipped_in_frame")
        if expected not in await svg.text_content():
            raise _Failure("office_figure_label")
        if not await figure.evaluate("""el => {
            const frame = el.querySelector("iframe");
            return frame.sandbox.value === "allow-scripts" && el.offsetWidth > 150 &&
              el.scrollWidth <= el.clientWidth + 1 && document.documentElement.scrollWidth <= innerWidth + 2;
        }"""):
            raise _Failure("office_figure_width")
        # A long post belongs to Mattermost's native Show more control.
        if lang == "sysml":
            more = block.locator(
                "xpath=ancestor::*[contains(@class,'post-message--collapsed')][1]"
            ).locator("#showMoreButton")
            if await more.count():
                await more.click(timeout=4000)
        # Let the host finish measuring both attachments after the permalink jump.
        await figure.scroll_into_view_if_needed(timeout=3500)
        coverage = await figure.evaluate("""async el => {
            const paint = () => new Promise(r => requestAnimationFrame(r));
            await document.fonts.ready;
            await paint(); await paint();
            el.scrollIntoView({block:"center", behavior:"instant"});
            await paint(); await paint();
            const box = el.getBoundingClientRect();
            const x = box.left + box.width / 2;
            return [Math.round(box.top),Math.round(box.bottom),innerHeight,
                [box.top+7,box.bottom-7].every(y=>el.contains(document.elementFromPoint(x,y)))];
        }""")
        print("Diagram viewport", path.stem, lang, coverage, flush=True)
        if not coverage[3]:
            raise _Failure("office_figure_obscured")
        await _shot(page, mm, path.with_stem(path.stem + "-" + lang))
        if path.stem.startswith("office-mobile") and lang == "sysml":
            child = figure.frame_locator("iframe")
            await child.get_by_role("button", name="Zoom in" if english else "拡大").click()
            await child.get_by_role(
                "button", name="Fit to width" if english else "全体表示"
            ).click()
            print("PASS narrow SysML fit, zoom and return", flush=True)
        await figure.get_by_role("button", name="Show source" if english else "原文を表示").click()
        source = await figure.locator("pre").inner_text()
        if ("connect sensor" if lang == "sysml" else "flowchart TD") not in source:
            raise _Failure("office_figure_source")
        await figure.get_by_role("button", name="Show diagram" if english else "図を表示").click()
        await svg.wait_for()
    print(f"PASS {path.stem} table, two sandboxed figures, source and back", flush=True)


async def _channel_start(page, mm, targets, path):
    """Leave the thread for the actual room and verify the narrow channel introduction."""
    channel = (await mm.api(f"/posts/{targets[0][0]}"))["channel_id"]
    room = await mm.api(f"/channels/{channel}", token=mm.token)
    if not re.fullmatch(r"[a-z0-9-]+", room["name"]):
        raise _Failure("office_channel_name")
    await page.goto(
        f"{mm.site}/labteam/channels/{room['name']}", wait_until="domcontentloaded", timeout=15000
    )
    await page.locator("#navbar .gc-pocket").tap(timeout=9000)
    dialog = page.locator("#gc-workspace[open]")
    await dialog.locator('[data-tab="palette"]').tap()
    await dialog.locator('[data-swatch="pastel"]').tap()
    await dialog.locator(".gc-dismiss").tap()
    intro = page.locator("#channelIntro")
    await intro.wait_for(state="visible", timeout=7000)
    await intro.evaluate("el=>el.scrollIntoView({block:'start',behavior:'instant'})")
    await page.evaluate(
        "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))"
    )
    await _shot(page, mm, path.with_stem(path.stem + "-channel"))
    if not await intro.evaluate("""el=>{
        const b=el.getBoundingClientRect(), y=b.top + parseFloat(getComputedStyle(el, "::before").height)/2;
        return b.left>=-1 && b.right<=innerWidth+1 && el.contains(document.elementFromPoint(innerWidth/2,y));
    }"""):
        raise _Failure("office_mobile_channel_obscured")
    print("PASS phone room header, palette and illustration visible together", flush=True)
    before = {p["id"] for p in await mm.posts(channel)}
    box = page.locator("#create_post #post_textbox")
    if await box.input_value():
        raise _Failure("office_phone_draft_not_empty")
    await page.locator("#navbar .gc-pocket").tap()
    await _choose_skill(dialog)
    await _shot(page, mm, path.with_stem(path.stem + "-ready"))
    await dialog.locator('[data-insert="validation"]').tap()
    await dialog.wait_for(state="hidden")
    if not (await box.input_value()).startswith("@タクミ 【入力欄】"):
        raise _Failure("office_phone_template")
    await _shot(page, mm, path.with_stem(path.stem + "-skill-draft"))
    await box.fill("")
    if before != {p["id"] for p in await mm.posts(channel)}:
        raise _Failure("office_phone_template_sent")
    print("PASS phone template in the main composer, no post sent", flush=True)


async def _view(page, mm, targets, path, metrics, *, private_channel):
    private = False
    page.set_default_timeout(5000)
    try:
        await page.goto(
            f"{mm.site}/labteam/pl/{targets[-1][0]}",
            wait_until="domcontentloaded",
            timeout=15000,
        )
        assignment = page.get_by_text("待機時間", exact=False).first
        chooser = page.get_by_text(
            re.compile(
                r"^(ブラウザで閲覧する|view in browser|use browser|open in browser)$", re.IGNORECASE
            )
        ).first
        modal = page.locator('[role="dialog"]:visible, .modal:visible').first
        await assignment.or_(chooser).or_(modal).first.wait_for(state="attached", timeout=15000)
        if await chooser.is_visible():
            await chooser.click()
            await chooser.wait_for(state="hidden", timeout=10000)
        await assignment.or_(modal).first.wait_for(state="attached", timeout=15000)
        dismiss = modal.get_by_role(
            "button",
            name=re.compile(
                r"^(skip( tour)?|got it|close|maybe later|スキップ|閉じる|後で|了解しました|わかりました|あとで)$",
                re.IGNORECASE,
            ),
        )
        for _ in range(3):
            if not await dismiss.first.is_visible():
                break
            await dismiss.first.click()
        await assignment.wait_for(state="attached", timeout=10000)
        rhs = page.locator("#rhsContainer:visible, .sidebar--right:visible").first
        if not await rhs.is_visible():
            root = targets[0][0]
            reply = page.locator(
                f'[id$="{root}"] [class*="reply-count"]:visible, '
                f'[id$="{root}"] [id*="replyCount"]:visible, '
                f'[id$="{root}"] button:visible'
            ).filter(has_text=re.compile(r"repl(?:y|ies)|返信", re.IGNORECASE))
            if await reply.first.is_visible():
                await reply.first.click()
        await page.evaluate("document.fonts.ready.then(() => true)")
        # The thread walkthrough is a floating coachmark, separate from a modal.
        # Use the client's own controls. Do not change the page or hide overlays with CSS.
        for label in ("了解", "いいえ、自分で調べます"):
            button = page.get_by_text(label, exact=True).first
            try:
                await button.wait_for(state="visible", timeout=2800)
            except PlaywrightTimeout:
                continue
            await button.click(timeout=3000)
            await button.wait_for(state="hidden", timeout=3000)
        await page.mouse.move(1, 1)
        await page.evaluate(
            "Promise.all(document.getAnimations().filter(a => a.effect.getTiming().iterations < Infinity).map(a => a.finished.catch(() => {})))"
        )
        if path.stem == "office-guest":
            guest_post = (
                page.locator(f'#threadViewerScrollContainer [id$="{targets[-1][0]}"]')
                .filter(has_text="未反映")
                .last
            )
            await guest_post.wait_for(state="visible", timeout=7000)
            await guest_post.scroll_into_view_if_needed()
            if (
                await page.locator(".gc-private-open").count()
                or not await page.locator("#ghostco-guide").count()
            ):
                raise _Failure("office_guest_access")
            await _shot(page, mm, path)
            await _workspace(page, mm, targets, path)
            print("PASS guest sees progress, no private action", flush=True)
            return
        failed = False
        for index, (post_id, word) in enumerate(targets):
            # Mattermost uses different ID prefixes in the channel and thread.
            selector = f'[id$="{post_id}"]:visible, [data-testid$="{post_id}"]:visible'
            post = page.locator(selector).filter(has_text=word).last
            thread_post = rhs.locator(selector).filter(has_text=word).last
            if await thread_post.is_visible():
                post = thread_post
            await post.wait_for()
            await post.evaluate("""el => el.scrollIntoView({block:'center',behavior:'instant'})""")
            await page.mouse.move(1, 1)
            await page.evaluate(
                "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))))"
            )
            row = await post.evaluate(_MEASURE, word)
            metrics.append(row)
            dest = path if index == 0 else path.with_stem(f"{path.stem}-{index}")
            # Each post is measured. Save the parent and final reply, plus any clipped row.
            if index in (0, len(targets) - 1) or not row[0] or row[1] < 12 or max(row[2:]) > 2:
                await _shot(page, mm, dest)
            if not row[0] or row[1] < 12 or max(row[2:]) > 2:
                failed = True
        if failed:
            raise _Failure("office_layout")
        await _theme(page, mm, path)
        await _brand(page, mm, path, private_channel=private_channel)
        await _workspace(page, mm, targets, path)
        await _palettes(page, mm, path)
        private = True
        await _private_link(page, mm, targets, path)
        if await page.locator("html").get_attribute("data-gc-palette") != "mint":
            raise _Failure("office_palette_persistence")
        if await page.locator("html.gc-channel-art").count():
            raise _Failure("office_room_banner_in_dm")
        print("PASS chosen palette survives private permalink reload", flush=True)
        if path.stem == "office-mobile":
            await _channel_start(page, mm, targets, path)
    except (Exception, asyncio.CancelledError):
        if private:
            with suppress(Exception):
                print(
                    "Private navigation diagnostics",
                    await page.evaluate("""() => [
                    document.querySelectorAll('.gc-private-open').length,
                    !!document.querySelector('.gc-private [role=status]'),
                    !!document.querySelector('#threadViewerScrollContainer'),
                    document.body.innerText.includes('変更と検査'),
                ]"""),
                    flush=True,
                )
            raise
        with suppress(Exception):
            counts = [
                [
                    await page.locator(f'[id*="{pid}"]').count(),
                    await page.get_by_text(word, exact=False).count(),
                ]
                for pid, word in targets
            ]
            print(f"Thread elements (ID/text): {counts}", flush=True)
            print(
                "Header diagnostics",
                await page.evaluate("""()=>[
                ['#global-header','.gc-bar','.gc-wordmark','#sbrSearchFormContainer',
                 'button.gc-pocket','#create_post #post_textbox','#post_textbox',
                 '.gc-role-marker','.gc-case','.gc-person','#gc-workspace[open]','#ghostco-guide[open]']
                .map(s=>document.querySelectorAll(s).length),
                document.activeElement.tagName,
                Array.from(document.querySelectorAll('#create_post textarea')).map(e=>e.id.slice(0,20)),
                Array.from(document.querySelectorAll('#global-header [id]')).map(e=>e.id.slice(0,32)).slice(0,20),
            ]"""),
                flush=True,
            )
        with suppress(Exception):
            await _shot(page, mm, path.with_stem(path.stem + "-failure") if path.exists() else path)
        raise


async def _header_clear(page, path):
    # Check the actual position, so a different setup prompt cannot silently
    # replace the one we just removed from this controlled test environment.
    selector = "#sbrSearchFormContainer .gc-pocket" if "mobile" in path.stem else "#global-header"
    top = await page.locator(selector).evaluate("n=>n.getBoundingClientRect().top")
    permission = await page.evaluate("Notification.permission")
    print(f"Header {path.stem} top={top} permission={permission}", flush=True)
    if not -1 <= top <= 20 or permission != "denied":
        raise _Failure("office_displaced_header")


async def _switch_language(dialog, src, dest):
    if await dialog.get_attribute("lang") != src:
        raise _Failure("office_initial_language")
    await dialog.locator("button.gc-language").click()
    if await dialog.get_attribute("lang") != dest:
        raise _Failure("office_language_switch")
    if await dialog.locator(".gc-body").evaluate("n=>n.scrollWidth>n.clientWidth+1"):
        raise _Failure("office_language_width")


async def _english_gallery(page, mm, path, control, target):
    dialog = page.locator("#gc-workspace[open]")
    phone = path.stem == "office-mobile"

    async def shot(suffix):
        await page.mouse.move(1, 1)
        if await dialog.evaluate("""d => [d, ...d.querySelectorAll(
            '.gc-tabs,.gc-tab,.gc-dialog-head,.gc-plan-nav,.gc-destination'
        )].some(n=>n.scrollWidth>n.clientWidth+1)"""):
            raise _Failure("office_en_width_" + suffix)
        await _shot(page, mm, path.with_stem(path.stem + "-en-" + suffix))

    await control.click()
    await dialog.wait_for()
    # The earlier explicit Japanese choice takes priority over the host locale.
    await _switch_language(dialog, "ja", "en")
    await page.keyboard.press("Escape")
    # A post permalink can be replaced with the channel URL by Mattermost.
    # Verify the language independently of whether the host reopens its sidebar.
    await mm.api(f"/users/{mm.owner}/patch", {"locale": "ja"}, method="PUT")
    await page.reload(wait_until="domcontentloaded", timeout=14000)
    workspace = page.locator("#gc-workspace")
    await workspace.wait_for(state="attached", timeout=12000)
    if await workspace.get_attribute("lang") != "en":
        raise _Failure("office_en_after_reload")
    print(
        f"PASS {path.stem} English preference over Japanese host on reload",
        "reply open" if await page.locator("#reply_textbox:visible").count() else "channel only",
        flush=True,
    )
    await mm.api(f"/users/{mm.owner}/patch", {"locale": "en"}, method="PUT")
    await page.goto(f"{mm.site}/labteam/pl/{target}", wait_until="domcontentloaded", timeout=14000)
    await control.wait_for(timeout=12000)
    await page.locator("#reply_textbox:visible").first.wait_for(timeout=9000)
    await page.wait_for_function(
        "document.documentElement.lang.startsWith('en') || document.querySelector('#reply_textbox')?.placeholder.toLowerCase().includes('reply')",
        timeout=4500,
    )
    await page.locator(".gc-private-open:visible").first.wait_for(timeout=9000)
    await page.evaluate("document.fonts.ready.then(()=>true)")
    if not phone and "Company" not in await control.inner_text():
        raise _Failure("office_en_header")
    await _header_clear(page, path)
    await _shot(page, mm, path.with_stem(path.stem + "-en"))
    await control.click()
    await dialog.wait_for()
    if await dialog.get_attribute("lang") != "en" or "Skills" not in await dialog.inner_text():
        raise _Failure("office_language_persistence")
    await shot("home")

    async def open_section(key):
        print(f"English view {path.stem} {key}", flush=True)
        await dialog.locator('[data-tab="home"]').click()
        await dialog.locator(f'[data-go="{key}"]').click()

    await open_section("desk")
    await _ready_desk(dialog)
    await _repository_guide(dialog, "en")
    if "Owner tools" not in await dialog.inner_text():
        raise _Failure("office_owner_menu_english")
    models = dialog.locator('details[data-command="!models"] summary')
    await models.click()
    if "Existing conversations" not in await dialog.inner_text() or await dialog.evaluate(
        "e=>e.scrollWidth>e.clientWidth+1"
    ):
        raise _Failure("office_runtimes_en")
    await _model_examples(dialog, "!models set dev NAME")
    setup_guide = dialog.locator('details[data-command="!models"] a')
    if "Read setup instructions" not in await setup_guide.inner_text():
        raise _Failure("office_runtimes_bilingual_guide")
    await shot("runtimes")
    await models.click()
    await dialog.locator('details[data-command="!consult"] summary').click()
    if "Start a new DM" not in await dialog.inner_text():
        raise _Failure("office_owner_menu_details")
    await shot("desk")
    print(f"PASS {path.stem} owner tools, keyboard, language, visibility", flush=True)
    await open_section("structure")
    if (
        "CEO (human)" not in await dialog.inner_text()
        or "Shiori" not in await dialog.inner_text()
        or await dialog.locator(".gc-org img").count() != 5
        or await dialog.locator('.gc-org li[data-role="ceo"] img').get_attribute("src")
        != badges()["ceo"]
    ):
        raise _Failure("office_en_directory")
    await shot("roles")
    await open_section("skills")
    await dialog.locator(".gc-filters input").fill("validation")
    card = dialog.locator('details[data-id="validation"]')
    await card.locator("summary").click()
    if not (await card.locator(".gc-template").inner_text()).startswith("@dev "):
        raise _Failure("office_en_skill_prefix")
    await shot("skills")
    await open_section("cases")
    await dialog.locator('.gc-state[data-state="DONE"]').first.wait_for()
    await shot("cases")
    await open_section("schedule")
    row = dialog.locator(".gc-plan-row").filter(has_text="ログイン画面の確認")
    await row.wait_for()
    if not (await dialog.locator(".gc-count").inner_text()).startswith("1 plan ·"):
        raise _Failure("office_plan_count")
    if "Weekly" not in await row.inner_text():
        raise _Failure("office_plan_language")
    await shot("schedule")
    await row.click()
    if not phone and not (await dialog.locator(".gc-template").inner_text()).startswith("@qa "):
        raise _Failure("office_en_plan_prefix")
    await open_section("calendar")
    plan = next(
        json.loads(item["value"])
        for item in await mm.api("/users/me/preferences")
        if item["category"] == "ghostco_plan"
    )
    await dialog.locator(f'[data-day="{plan["start"][:10]}"]').click()
    await row.wait_for()
    await shot("calendar")
    await dialog.locator('[data-action="new"]').click()
    field = dialog.locator('form [name="title"]')
    await field.fill("Unsaved plan")
    await dialog.locator("button.gc-language").click()
    if await field.input_value() != "Unsaved plan" or await dialog.get_attribute("lang") != "en":
        raise _Failure("office_plan_edited_during_switch")
    await page.keyboard.press("Escape")
    await control.click()
    await open_section("palette")
    await shot("colors")
    await _switch_language(dialog, "en", "ja")
    await dialog.locator('[data-tab="home"]').click()
    if "スキル" not in await dialog.inner_text():
        raise _Failure("office_language_restore")
    await page.keyboard.press("Escape")
    print(f"PASS {path.stem} English gallery, reload and Japanese restore", flush=True)


async def _english_room(page, mm, targets, path, sample):
    """Reopen the conversation in the English Mattermost client at this width."""
    await mm.api(f"/users/{mm.owner}/patch", {"locale": "en"}, method="PUT")
    try:
        await page.goto(
            f"{mm.site}/labteam/pl/{targets[-1][0]}", wait_until="domcontentloaded", timeout=15000
        )
        phone = path.stem == "office-mobile"
        control = page.locator(
            "#sbrSearchFormContainer .gc-pocket" if phone else "#global-header .gc-home"
        )
        await control.wait_for(timeout=12000)
        await page.locator("#reply_textbox:visible").first.wait_for(timeout=9000)
        await page.wait_for_function(
            "document.documentElement.lang.startsWith('en') || document.querySelector('#reply_textbox')?.placeholder.toLowerCase().includes('reply')",
            timeout=4500,
        )
        await page.evaluate("document.fonts.ready.then(()=>true)")
        await page.mouse.move(1, 1)
        await _header_clear(page, path)
        await _english_gallery(page, mm, path, control, targets[-1][0])
        if sample:
            await control.click()
            await _switch_language(page.locator("#gc-workspace[open]"), "ja", "en")
            await page.keyboard.press("Escape")
            await _figures(page, mm, sample, path.with_stem(path.stem + "-en"))
        print(f"PASS {path.stem} English room with no setup banner", flush=True)
    finally:
        await mm.api(f"/users/{mm.owner}/patch", {"locale": "ja"}, method="PUT")


async def lab_chrome(pw):
    return await pw.chromium.launch(
        channel="chrome",
        chromium_sandbox=True,
        timeout=15000,
        args=[
            "--disable-background-networking",
            "--disable-quic",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            "--proxy-server=http://127.0.0.1:1",
            "--proxy-bypass-list=127.0.0.1",
        ],
    )


async def lab_session(mm, context, *, guest=False, member=None):
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", mm.site):
        raise _Failure("office_origin")
    if member is not None:
        if guest or (await mm.api("/users/me", token=member[1]))["id"] != member[0]:
            raise _Failure("office_member")
        uid, token = member
    else:
        uid, token = (mm.third, mm.other) if guest else (mm.owner, mm.admin)

    async def local(route):
        if route.request.url.startswith(mm.site + "/"):
            await route.continue_()
        else:
            await route.abort()

    async def socket(ws):
        if ws.url.startswith("ws" + mm.site[4:] + "/api/v4/websocket"):
            ws.connect_to_server()
        else:
            await ws.close()

    # A new isolated Chrome profile defaults to asking about
    # notifications. Deny them for this disposable origin only.
    await context.grant_permissions([], origin=mm.site)
    await context.route("**/*", local)
    await context.route_web_socket("**/*", socket)
    await context.add_cookies(
        [
            {
                "url": mm.site,
                "name": "MMAUTHTOKEN",
                "value": token,
                "httpOnly": True,
            },
            {"url": mm.site, "name": "MMUSERID", "value": uid},
            *(
                [{"url": mm.site, "name": "MMCSRF", "value": mm.csrf[uid]}]
                if uid in mm.csrf
                else []
            ),
        ]
    )


async def _run(mm, channel, root, output, metrics, speakers):
    if os.getenv("GHOSTCO_BROWSER_CHANNEL") != "chrome":
        raise _Failure("office_chrome")
    targets = await _posts(mm, channel, root, speakers)
    sample = await _diagram_sample(mm) if speakers else None

    errors = []
    async with async_playwright() as pw:
        browser = await lab_chrome(pw)
        try:
            for name, width, height in (
                ("desktop", 1440, 1080),
                ("mobile", 390, 844),
                ("guest", 1220, 940),
            ):
                context = await browser.new_context(
                    viewport={"width": width, "height": height},
                    device_scale_factor=3 if width < 500 else 2,
                    has_touch=name == "mobile",
                    locale="ja-JP",
                    service_workers="block",
                )
                try:
                    await lab_session(mm, context, guest=name == "guest")
                    page = await context.new_page()
                    rows = metrics[name] = []
                    async with asyncio.timeout(60):
                        await _view(
                            page,
                            mm,
                            targets,
                            output / f"office-{name}.png",
                            rows,
                            private_channel=bool(speakers),
                        )
                    if name == "guest":
                        continue
                    if sample:
                        async with asyncio.timeout(40):
                            await _figures(page, mm, sample, output / f"office-{name}.png")
                    if speakers:
                        async with asyncio.timeout(65):
                            await _english_room(
                                page, mm, targets, output / f"office-{name}.png", sample
                            )
                    print(
                        f"PASS {name} {width}x{height} targets={len(rows)} min_font={min(row[1] for row in rows)} max_overflow={max(max(row[2:]) for row in rows)}",
                        flush=True,
                    )
                except _Failure as exc:
                    print(f"Screen {name}: {exc} rows={rows}", flush=True)
                    errors.append(str(exc))
                except (BrowserError, TimeoutError) as exc:
                    print(f"Screen {name}: {type(exc).__name__} rows={rows}", flush=True)
                    errors.append("office_view")
                finally:
                    await context.close()
        finally:
            await browser.close()
    if errors:
        raise _Failure(errors[0])


async def capture(
    mm, channel: str, root: str, output: Path, *, speakers: dict[str, str] | None = None
) -> None:
    """Rows per viewport: visible, font px, post overflow px, page overflow px."""
    metrics = {}
    try:
        output.mkdir(parents=True, exist_ok=True)
        async with asyncio.timeout(260):
            await _run(mm, channel, root, output, metrics, speakers or {})
    except _Failure as exc:
        raise RuntimeError(str(exc)) from None
    except TimeoutError:
        raise RuntimeError("office_timeout") from None
    except Exception:  # noqa: BLE001 - never expose driver or API details to CI
        raise RuntimeError("office_capture") from None
    finally:
        try:
            (output / "office-layout.json").write_text(json.dumps(metrics), encoding="utf-8")
        except OSError:
            raise RuntimeError("office_metrics") from None
