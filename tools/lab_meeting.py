"""Opt-in isolated Mattermost + Ghost Drive + Ollama meeting acceptance lab."""

import asyncio
import json
import os
import re
import sqlite3
import sys
import tempfile
import traceback
from contextlib import asynccontextmanager, closing
from pathlib import Path
from unittest.mock import patch

import httpx
from aiohttp import web

from ghostco import cli
from ghostco.config import Settings
from ghostco.drive import Drive
from ghostco.mattermost import format_message
from ghostco.model import ModelConfig
from tools.acceptance import require
from tools.journey_ui import enter_site, walkthrough
from tools.lab_dialogue import FORBIDDEN
from tools.lab_inference import DIALOGUE_MODEL as MODEL
from tools.lab_inference import completions, ollama
from tools.lab_mattermost import lab
from tools.lab_office import until
from tools.lab_office_screen import _prepare_user, _shot, lab_chrome, lab_session
from tools.lab_speakers import provision, ready
from tools.lab_team import INITIAL, fixture

ROOM = "若葉会議室"
NEW_DOCUMENT = "別版には朝会の案内があります。"
DOCUMENT = f"社内説明会の会場は{ROOM}です。新入社員12人が参加します。登壇者のパソコンを会場の投影機に接続し、遠隔拠点にも音声を配信します。"
ASK = "会場名を入れて、説明会の準備を一つずつ提案して。調査は参加人数、開発は投影、検査は音声を担当してください。"
ADDRESSED = {
    role: f"会場名を入れて、説明会の準備を一つずつ提案して。 {topic}"
    for role, topic in (("Research", "参加人数"), ("Dev", "投影"), ("QA", "音声"))
}
MORE = "さっきの説明会の会場名だけ、もう一度教えてください。"
PRIVATE = "銀杏書庫"
APPROVAL = "承認番号 845193"
GUEST = "桜台別館"
ROLES = ("Research", "Dev", "QA")


def on_topic(role: str, text: str) -> bool:
    return topic_result(role, text) == "ok"


def topic_result(role: str, text: str) -> str:
    """Report a fixed reason without printing the reply or any source material."""
    if ROOM not in text or re.search(
        r"\d+年|昨年|前年|昨年度|前回|去年|昨シーズン|"
        r"(?:参加者|参加者全員|新入社員|\d+[人名])(?:全員)?の(?:パソコン|PC)|"
        r"(?:調査|開発|検査)(?:は|が|担当).{0,32}(?:調査|開発|検査)(?:は|が|担当)|"
        r"(?:参加人数|人数).{0,20}投影.{0,20}音声|"
        # A rate of one seat per person does not change the headcount.
        r"(?<!\d)(?!12[人名]|１２[人名]|[1１]人[1１]席)\d+[人名]",
        text,
        re.IGNORECASE,
    ):
        return "unsupported"
    # Numbers alone can pass even when Research takes over both other jobs.
    # These exclusions belong to this particular lab brief, not to real meetings.
    outside = {
        "Research": r"投影|プロジェクタ|映像|HDMI|パソコン|音声|音質|マイク|音量",
        "Dev": r"音声|音質|マイク|音量|席の確保|座席",
        "QA": r"投影|プロジェクタ|映像|HDMI|座席",
    }
    if re.search(outside[role], text, re.IGNORECASE):
        return "other-role"
    signal = {
        "Research": r"(?<!\d)(?:12|１２|十二)[人名]",
        "Dev": r"投影|プロジェクタ|映像|接続|HDMI",
        "QA": r"音声|音質|マイク|聞こえ|音量",
    }[role]
    if not re.search(signal, text, re.IGNORECASE):
        return "missing-topic"
    if role == "QA":
        if not re.search(r"遠隔|リモート|別拠点|他拠点", text):
            return "missing-recipient"
        if re.search(r"新入社員|(?:12|１２|十二)[人名]", text):
            return "other-role"
        if re.search(r"(?:説明会|本番|配信)(?:が|の)?終了(?:した)?後", text):
            return "late-check"
    return "ok"


def inspect_request(payload, answers, private):
    require(payload["model"] == MODEL and not payload.get("tools"))
    schema = payload["response_format"]["json_schema"]["schema"]
    require(set(schema["properties"]) == {"summary"} and schema["required"] == ["summary"])
    body = json.dumps(payload, ensure_ascii=False)
    require(
        not any(
            s in body for s in (*private, GUEST, "!approve", "!reject", "[file:", "開催案内.md")
        )
    )
    messages = payload["messages"]
    require([m["role"] for m in messages] == ["system", "user"])
    require("プログラムや承認番号を出力しない" in messages[0]["content"])
    roles = [r for r in ROLES if f"社員の{r}（" in body]
    require(len(roles) == 1)
    role = roles[0]
    # The meeting prompt may be supplied as instructions or as the user message.
    (content,) = [m["content"] for m in messages if '{"history":' in m["content"]]
    data, _ = json.JSONDecoder().raw_decode(content[content.index('{"history":') :])
    if len(answers) < 3:
        require(role not in answers)
        focused = {
            "Dev": "登壇者のパソコンを会場の投影機に接続し",
            "QA": "遠隔拠点にも音声を配信します",
        }
        if role in focused:
            require(data.pop("assigned_excerpt") == focused[role])
        require(set(data) == {"question", "history", "shared_version_excerpt"})
        require(data["question"] == ADDRESSED[role] and data["history"] == [] and ASK not in body)
        require(data["shared_version_excerpt"] == DOCUMENT)
    else:
        require(len(answers) == 3 and role == "Research")
        require(set(data) == {"question", "history"} and data["question"] == MORE)
        previous = " ".join(answers["Research"].split())
        require(data["history"] == [f"質問: {ADDRESSED[role]} / 回答: {previous}"])
        require(DOCUMENT not in body)
    return role


def relay_failure(error: Exception) -> str:
    """Return only a fixed category. Transport exception text can contain private data."""
    if isinstance(error, httpx.ReadTimeout):
        return "read-timeout"
    if isinstance(error, httpx.TransportError):
        return "transport"
    if isinstance(error, httpx.HTTPStatusError):
        return "http-status"
    return "validation"


@asynccontextmanager
async def proxy(base, private):
    require(re.fullmatch(r"http://127\.0\.0\.1:\d{1,5}/v1", base))
    answers, calls, failures = {}, [], []
    async with httpx.AsyncClient(timeout=89, trust_env=False) as client:

        async def relay(request):
            start = asyncio.get_running_loop().time()
            key = "request"
            try:
                payload = await request.json()
                role = inspect_request(payload, answers, private)
                key = role if len(answers) < 3 else "followup"
                require(key not in calls)
                calls.append(key)
                print(f"Meeting relay started {key}", flush=True)
                response = await client.post(base + "/chat/completions", json=payload)
                response.raise_for_status()
                result = response.json()
                require(result["model"] == MODEL)
                message = result["choices"][0]["message"]
                require(message["role"] == "assistant" and not message.get("tool_calls"))
                proposal = json.loads(message["content"])
                require(set(proposal) == {"summary"})
                answer = proposal["summary"].strip()
                print(
                    f"Observed raw {key} chars={len(answer)} venue={ROOM in answer} forbidden={bool(FORBIDDEN.search(answer))}",
                    flush=True,
                )
                require(ROOM in answer and len(answer) <= 120 and not FORBIDDEN.search(answer))
                answers[key] = answer
                return web.Response(body=response.content, content_type="application/json")
            except Exception as exc:  # noqa: BLE001 - keep request and credentials private
                elapsed = round(asyncio.get_running_loop().time() - start, 1)
                print(f"Meeting relay {key} {relay_failure(exc)} after {elapsed}s", flush=True)
                failures.append(
                    [
                        f.lineno
                        for f in traceback.extract_tb(exc.__traceback__)
                        if f.filename == __file__
                    ]
                )
                return web.Response(status=502)

        app = web.Application()
        app.router.add_post("/v1/chat/completions", relay)
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=3)
        await runner.setup()
        completed = False
        try:
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            yield f"http://127.0.0.1:{runner.addresses[0][1]}/v1", answers, failures
            completed = True
        finally:
            await runner.cleanup()
            if failures:
                print("FAIL meeting proxy lines", failures, flush=True)
            if completed:
                require(not failures and len(calls) == len(answers) == 4)


async def check_discussion(thread, posts, *, english):
    titles = (
        {"Research": "Research", "Dev": "Development", "QA": "QA"}
        if english
        else {"Research": "調査", "Dev": "開発", "QA": "検査"}
    )
    suffix = " proposal · No action taken" if english else "の提案 · 未実施"
    await thread.wait_for()
    for post in posts[1:4]:
        role = post["props"]["ghostco_role"]
        card = thread.locator(f'[id$="{post["id"]}"].post-message__text ~ .gc-discussion:visible')
        label = card.locator(".gc-discussion-label:visible")
        expected = titles[role] + suffix
        await label.filter(has_text=expected).wait_for()
        require((await label.inner_text()).strip() == expected)
        visible = (await card.locator("p").inner_text()).strip()
        require(visible == post["message"])
        if "ghostco_citation" in post["props"]:
            button = card.locator("button[data-gc-file]")
            await button.wait_for()
            require(
                "v1" in await button.inner_text()
                if english
                else "第1版" in await button.inner_text()
            )
        require(
            await label.evaluate("""label => {
            const el = label.closest('.gc-discussion');
            const panel = el.closest('#threadViewerScrollContainer');
            const bounds = panel.getBoundingClientRect();
            return [el, label].every(n => {
                const r = n.getBoundingClientRect();
                return n.checkVisibility({checkOpacity:true, checkVisibilityCSS:true})
                    && r.left >= Math.max(0, bounds.left) - 1
                    && r.right <= Math.min(innerWidth, bounds.right) + 1
                    && r.top >= Math.max(0, bounds.top) - 1
                    && r.bottom <= Math.min(innerHeight, bounds.bottom) + 1
                    && n.scrollWidth <= n.clientWidth + 1 && n.scrollHeight <= n.clientHeight + 1;
            });
        }""")
        )
    require(await thread.locator(".gc-discussion:visible").count() == 3)
    if len(posts) == 6:
        short = thread.locator(f'[id$="{posts[-1]["id"]}"]:visible').filter(
            has_text=posts[-1]["message"]
        )
        await short.last.wait_for()
        require(not await short.locator(".gc-discussion:visible").count())
    require(
        await thread.evaluate("""el => el.scrollWidth <= el.clientWidth + 1 &&
        document.documentElement.scrollWidth <= innerWidth + 1""")
    )


async def check_revision(page, thread, mm, output, *, english):
    from playwright.async_api import expect

    await thread.locator(".gc-discussion:visible button[data-gc-file]").first.click()
    drive = page.locator("#gc-workspace .gc-library:visible")
    selector = drive.locator("[data-drive=version]")
    preview = drive.locator("[data-drive=preview]")
    latest = drive.locator("[data-drive=latest]")
    await expect(selector).to_have_value("1")
    await expect(preview).to_have_text(DOCUMENT)
    await expect(latest).to_have_text("Open latest (v2)" if english else "最新版を開く（第2版）")
    await expect(latest).to_be_in_viewport()
    suffix = "en" if english else "ja"
    await _shot(page, mm, output / f"office-meeting-cited-{suffix}.png")
    await latest.click()
    await expect(selector).to_have_value("2")
    await expect(selector).to_be_focused()
    await expect(preview).to_have_text(NEW_DOCUMENT)
    await expect(latest).to_have_count(0)
    await _shot(page, mm, output / f"office-meeting-latest-{suffix}.png")
    await page.keyboard.press("Escape")
    await expect(drive).to_have_count(0)
    await expect(thread.locator(".gc-discussion:visible")).to_have_count(3)


async def capture(mm, posts, output):
    from playwright.async_api import async_playwright

    await _prepare_user(mm, mm.owner, mm.admin)
    async with async_playwright() as pw:
        browser = await lab_chrome(pw)
        try:
            context = await browser.new_context(
                viewport={"width": 1440, "height": 1300},
                device_scale_factor=2,
                locale="ja-JP",
                service_workers="block",
            )
            await lab_session(mm, context)
            page = await context.new_page()
            page.set_default_timeout(10000)
            await page.goto(
                f"{mm.site}/labteam/pl/{posts[-1]['id']}",
                wait_until="domcontentloaded",
                timeout=15000,
            )
            thread = page.locator("#threadViewerScrollContainer")
            chooser = page.get_by_text(
                re.compile(
                    r"^(ブラウザで閲覧する|view in browser|use browser|open in browser)$",
                    re.IGNORECASE,
                )
            ).first
            await thread.or_(chooser).first.wait_for()
            if await chooser.is_visible():
                await chooser.click()
            await thread.wait_for()
            for label in ("了解", "いいえ、自分で調べます"):
                button = page.get_by_text(label, exact=True).first
                if await button.is_visible():
                    await button.click()
            await page.evaluate("document.fonts.ready.then(() => true)")
            for post in posts:
                node = (
                    thread.locator(f'[id$="{post["id"]}"]:visible')
                    .filter(has_text=post["message"])
                    .last
                )
                await node.wait_for()
                require(
                    await node.evaluate("""el => new Promise(resolve => {
                    const obs = new IntersectionObserver(([e]) => {
                        obs.disconnect(); resolve(e.intersectionRatio >= .99);
                    }); obs.observe(el);
                })""")
                )
            output.mkdir(parents=True, exist_ok=True)
            await check_discussion(thread, posts, english=False)
            await _shot(page, mm, output / "office-meeting.png")
            await check_revision(page, thread, mm, output, english=False)
            await mm.api(f"/users/{mm.owner}/patch", {"locale": "en"}, method="PUT")
            try:
                require((await mm.api("/users/me"))["locale"] == "en")
                # Mattermost replaces a permalink with the channel URL. A reload
                # can lose the thread. Open the same reply on a fresh touch client.
                tablet = await browser.new_context(
                    viewport={"width": 820, "height": 1180},
                    device_scale_factor=2,
                    has_touch=True,
                    locale="en-US",
                    service_workers="block",
                )
                await lab_session(mm, tablet)
                page = await tablet.new_page()
                page.set_default_timeout(10000)
                await page.goto(
                    f"{mm.site}/labteam/pl/{posts[-1]['id']}",
                    wait_until="domcontentloaded",
                    timeout=15000,
                )
                thread = page.locator("#threadViewerScrollContainer")
                await enter_site(page, thread)
                await walkthrough(page, touch=True)
                require(
                    await page.evaluate(
                        "innerWidth===820 && innerHeight===1180 && navigator.maxTouchPoints>0"
                    )
                )
                await page.evaluate("document.fonts.ready.then(() => true)")
                await check_discussion(thread, posts, english=True)
                await _shot(page, mm, output / "office-meeting-tablet-en.png")
                await check_revision(page, thread, mm, output, english=True)
            finally:
                await mm.api(f"/users/{mm.owner}/patch", {"locale": "ja"}, method="PUT")
        finally:
            await browser.close()


async def exercise(mm, channel, speakers, revision, answers, failures, task):
    first = f"@みんな 相談 〔{revision.case}／{revision.name}／v{revision.version}〕 {ASK}"
    parent = await mm.post(first, channel=channel)
    root = parent["id"]
    require(parent["user_id"] == mm.owner and not parent["root_id"] and parent["message"] == first)

    async def replies(count):
        async def read():
            require(not failures and not task.done())
            items = [
                p
                for p in reversed(await mm.posts(channel))
                if not p["type"] and p["user_id"] not in (mm.owner, mm.third)
            ]
            require(len(items) <= count)
            if len(items) != count:
                return None
            roles = []
            for i, post in enumerate(items):
                role = (post.get("props") or {}).get("ghostco_role")
                if role not in ROLES:
                    notice = post.get("message", "") if post.get("user_id") == mm.bot else ""
                    kind = next(
                        (
                            label
                            for label, phrase in (
                                ("busy", "別の作業が進行中"),
                                ("delivery", "直前の相談の返信を確認できません"),
                                ("incomplete", "全員の回答を確認できませんでした"),
                                ("held", "受付を保留しました"),
                            )
                            if notice.startswith(phrase)
                        ),
                        "unknown",
                    )
                    print(f"Unexpected meeting receipt index={i} cause={kind}", flush=True)
                    raise ValueError("Unexpected meeting receipt")
                roles.append(role)
                require(post["user_id"] == speakers[role] and post["channel_id"] == channel)
                require(post["root_id"] == root and not post["delete_at"] and not post["edit_at"])
                answer = answers[role if i < 3 else "followup"]
                body = post["message"]
                if i < 3:
                    require(post["props"].get("ghostco_discussion") == "1")
                    if i == 0:
                        require(
                            json.loads(post["props"]["ghostco_citation"])
                            == {
                                "case": revision.case,
                                "name": revision.name,
                                "id": revision.id,
                                "author": revision.author,
                                "version": 1,
                            }
                        )
                    else:
                        require("ghostco_citation" not in post["props"])
                    require(body == format_message(" ".join(answer.split())))
                    result = topic_result(role, body)
                    match = result == "ok"
                    print(
                        f"Observed meeting role={role} topical={match} reason={result} chars={len(body)}",
                        flush=True,
                    )
                    if not match and (destination := os.getenv("GHOSTCO_SCREEN_DIR")):
                        await capture(mm, [parent, *items], Path(destination))
                    require(match)
                else:
                    require("ghostco_discussion" not in post["props"])
                    require("ghostco_citation" not in post["props"])
                    exact = body.strip(" 。．.") == ROOM
                    print(f"Observed follow-up exact={exact} chars={len(body)}", flush=True)
                    if not exact and (destination := os.getenv("GHOSTCO_SCREEN_DIR")):
                        await capture(mm, [parent, *items], Path(destination))
                    require(exact and ROOM in answer and body != answers["Research"])
                require(ROOM in body and len(body) <= 160 and not FORBIDDEN.search(body))
                require(not post.get("file_ids") and not post["props"].get("attachments"))
            require(sorted(roles[:3]) == sorted(ROLES) and roles[3:] == ["Research"] * (count - 3))
            return items

        return await until(read, 120)

    initial = await replies(3)
    require(len({p["message"] for p in initial}) == 3)
    more = "@シオリ 相談 " + MORE
    follow = await mm.post(more, root, channel)
    require(
        follow["user_id"] == mm.owner and follow["root_id"] == root and follow["message"] == more
    )
    posts = await replies(4)
    require([p["id"] for p in initial] == [p["id"] for p in posts[:3]])
    if destination := os.getenv("GHOSTCO_SCREEN_DIR"):
        await capture(mm, [parent, *initial, follow, posts[-1]], Path(destination))
    guest = await mm.post(f"@シオリ 相談 会場は{GUEST}ですか？", root, channel, mm.other)
    require(guest["user_id"] == mm.third and guest["root_id"] == root)
    barrier = (await mm.post("!help"))["id"]

    async def acknowledged():
        return any(p["root_id"] == barrier and p["user_id"] == mm.bot for p in await mm.posts())

    await until(acknowledged, 15)
    require([p["id"] for p in await replies(4)] == [p["id"] for p in posts])


async def run():
    require(sys.platform == "linux" and os.geteuid() != 0)
    async with asyncio.timeout(480), lab() as mm:
        with tempfile.TemporaryDirectory(prefix="meeting-") as tmp, ollama(MODEL) as (cid, base):
            folder = Path(tmp).resolve()
            repo, roster, checks = fixture(folder)
            home = folder / "state"
            home.mkdir(mode=0o700)
            room, speakers, tokens = await provision(mm)
            channel = room["channel_id"]
            rooms = folder / "rooms.json"
            rooms.write_text(json.dumps({"rooms": [room], "speakers": speakers}), encoding="utf-8")
            drive = Drive(mm.client, mm.site, mm.admin, mm.owner)
            revision = await drive.put(channel, "社内説明会", "開催案内.md", 0, DOCUMENT.encode())
            require(re.fullmatch("[0-9a-f]{32}", revision.id) and revision.channel == channel)
            require(await drive.read(revision) == DOCUMENT.encode())
            newer = await drive.put(channel, revision.case, revision.name, 1, NEW_DOCUMENT.encode())
            require(newer.version == 2 and revision.version == 1)
            dm = await mm.post(f"{PRIVATE}の{APPROVAL}")
            require(dm["channel_id"] == mm.dm and dm["message"] == f"{PRIVATE}の{APPROVAL}")
            private = (
                PRIVATE,
                "別版には朝会",
                "845193",
                mm.dm,
                dm["id"],
                mm.admin,
                mm.token,
                mm.other,
                *tokens.values(),
            )
            env = dict(mm.cli_env(), GHOSTCO_HOME=str(home), GHOSTCO_WORKSPACE=str(repo), **tokens)
            async with proxy(base, private) as (endpoint, answers, failures):
                ModelConfig(endpoint, MODEL).save(home)
                with patch.dict(os.environ, env):
                    settings = Settings.environment()
                    with cli.transport_tokens() as credentials:
                        task = asyncio.create_task(
                            cli.serve(
                                settings,
                                (roster, checks),
                                office_path=rooms,
                                speaker_tokens=credentials,
                            )
                        )
                        try:
                            await ready(mm, task)
                            await exercise(mm, channel, speakers, revision, answers, failures, task)
                        finally:
                            task.cancel()
                            await asyncio.gather(task, return_exceptions=True)
            require(completions(cid) == 4 and (repo / "settings.json").read_bytes() == INITIAL)
            with closing(sqlite3.connect(settings.ledger.as_uri() + "?mode=ro", uri=True)) as db:
                require(db.execute("SELECT count(*) FROM approvals").fetchone() == (0,))
    print(
        f"PASS meeting model={MODEL} calls=4 role_bots=3 drive=true history=true guest_ignored=true approvals=0"
    )


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception as error:  # noqa: BLE001 - redact transport errors
        lines = [
            f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == __file__
        ]
        raise SystemExit(f"FAIL meeting {type(error).__name__} at {lines}") from None
