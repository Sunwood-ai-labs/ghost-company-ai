"""Opt-in Ubuntu lab. Real Mattermost authors and Docker runs, scripted inference."""

import asyncio
import base64
import json
import os
import re
import sqlite3
import sys
import tempfile
import traceback
import unicodedata
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ghostco import cli, router
from ghostco.avatars import render
from ghostco.config import Settings
from ghostco.host import IMAGE
from ghostco.ledger import Ledger, Scope
from ghostco.model import Model, ModelConfig, Proposal
from ghostco.names import Names
from ghostco.review import review
from tools.acceptance import require
from tools.drive_evidence import approval_files, checked_vote, review_choice
from tools.lab_mattermost import docker, lab
from tools.lab_office import until
from tools.lab_owner_desk import exercise as exercise_owner_desk
from tools.lab_team import DEV, INITIAL, dm_body, fixture

REQUEST = "@all ログインの待機時間が短くて失敗することがあります。原因を調べて、修正と検査までお願いします。"
HANDLES = {"Research": "shiori", "Dev": "takumi", "QA": "mio"}
INDIVIDUAL = "@shiori ログイン時の再現条件だけ、もう一度調べてください。"
FINDING = "登録資料では待機1秒で失敗し、30秒で成功しました。"
SUMMARY = "設定の待機時間を30秒に変更しました。"


class FakeBrowser:
    def __init__(self, home):
        self.questions = []

    def select(self, profile):
        require(profile == "public")
        return profile

    async def ask(self, selection, question, answer, *, include_source=True):
        require(selection == "public")
        self.questions.append(question)
        return FINDING


async def observer_badge():
    """Illustrate the observer for the disposable server only."""
    from playwright.async_api import async_playwright

    async with asyncio.timeout(35), async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=13000
        )
        try:
            page = await browser.new_page(
                viewport={"width": 256, "height": 256}, offline=True, service_workers="block"
            )
            svg = """<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256">
            <rect width="256" height="256" fill="#cdeedb"/>
            <path d="M21 256Q28 181 128 181T235 256" fill="#287463"/>
            <path d="M90 180 128 231 166 180" fill="white"/>
            <circle cx="128" cy="112" r="83" fill="#75514e"/>
            <circle cx="128" cy="125" r="67" fill="#ffdfc9"/>
            <path d="M51 117Q49 43 132 43Q205 43 204 116Q158 107 133 76Q107 113 51 117" fill="#75514e"/>
            <g stroke="#342e57" fill="none" stroke-width="11" stroke-linecap="round">
            <path d="M100 126V136 M156 126V136 M114 157Q128 170 142 157"/></g>
            </svg>"""
            await page.set_content('<!doctype html><body style="margin:0">' + svg, timeout=2500)
            return await page.screenshot(type="png", timeout=2500)
        finally:
            await browser.close()


async def compare_badges(images, saved):
    """Match each returned avatar to its owner even after server-side resizing."""
    require(images.keys() == saved.keys() and len(set(saved.values())) == 6)
    if set(images.values()) == set(saved.values()):
        require(images == saved)
        return
    from playwright.async_api import async_playwright

    async with asyncio.timeout(30), async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=12000
        )
        try:
            page = await browser.new_page(offline=True, service_workers="block")
            pairs = [
                [base64.b64encode(data).decode() for data in (images[k], saved[k])] for k in images
            ]
            matched = await page.evaluate(
                """async rows => {
                const read = async payload => {
                    const img = new Image();
                    img.src = 'data:image/png;base64,' + payload;
                    await img.decode();
                    const canvas = document.createElement('canvas');
                    canvas.width = canvas.height = 48;
                    const ctx = canvas.getContext('2d');
                    ctx.imageSmoothingQuality = 'high';
                    ctx.drawImage(img,0,0,48,48);
                    return ctx.getImageData(0,0,48,48).data;
                };
                const pairs = await Promise.all(rows.map(r => Promise.all(r.map(read))));
                const delta = (a,b) => a.reduce((s,v,i) => s + Math.abs(v-b[i]),0)/a.length;
                return pairs.every(([ref,pic],i) => {
                    const d = delta(ref,pic);
                    return d < 10 && pairs.every(([other],j) => j === i || delta(other,pic) > d);
                });
            }""",
                pairs,
            )
            require(matched)
        finally:
            await browser.close()


async def set_lab_avatars(mm, speakers):
    """Only the isolated fixture may upload the images. Production CLI only exports."""
    require(re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}", mm.site))
    require(str(mm.client.base_url).rstrip("/") == mm.site)
    owner = await mm.api("/users/me")
    require(owner["username"] == "ceo" and owner["id"] == mm.owner and not owner.get("is_bot"))
    require(set(speakers) == set(HANDLES))
    audience = {
        "coordinator": mm.bot,
        **speakers,
        "ceo": mm.owner,
        "observer": mm.third,
    }
    require(len(set(audience.values())) == 6)
    for role, uid in audience.items():
        profile = await mm.api("/users/" + uid)
        require(profile["id"] == uid)
        human = role in ("ceo", "observer")
        name = role if human else ("rin" if uid == mm.bot else HANDLES[role])
        require(profile["username"] == name and bool(profile.get("is_bot")) != human)
    try:
        images = await render()
    except RuntimeError as exc:
        # Never include driver details or access tokens in a public job log.
        cause = exc.__context__ or exc
        frames = [
            f.lineno
            for f in traceback.extract_tb(cause.__traceback__)
            if Path(f.filename).name == "avatars.py"
        ]
        print(f"Avatar renderer: {type(cause).__name__} in avatars.py {frames}", flush=True)
        raise
    images["observer"] = await observer_badge()
    require(set(images) == {role.lower() for role in audience} and len(set(images.values())) == 6)
    headers = {"Authorization": "Bearer " + mm.admin}
    saved = {}
    for role, uid in audience.items():
        path = f"/api/v4/users/{uid}/image"
        response = await mm.client.post(
            path,
            headers=headers,
            files={"image": ("avatar.png", images[role.lower()], "image/png")},
        )
        require(response.is_success)
        result = await mm.client.get(path, headers=headers)
        require(result.is_success and result.content.startswith(b"\x89PNG\r\n\x1a\n"))
        saved[role.lower()] = result.content
    await compare_badges(images, saved)
    print("PASS six distinct avatars on four disposable bots, CEO and observer", flush=True)


async def request_review(mm, channel, root, topic, refs, diff, *, ui=None, explicit_page=False):
    """Verify the same public case number and private sealed version, not just any DM."""
    room = [p for p in await mm.posts(channel) if p["root_id"] == root and p["user_id"] == mm.bot]
    latest = room[0]
    number = re.search(r"G-[0-9A-F]{4}-[0-9A-F]{4}", latest["message"])
    parent = await mm.api(f"/posts/{topic}")
    require(number and number[0] in parent["message"] and "未反映" in latest["message"])
    require(latest["props"]["ghostco_owner"] == mm.owner)
    for item in room:
        require(not any(key in json.dumps(item["props"]) for key in (topic, mm.dm, *refs)))
    previous = {p["id"] for p in await mm.posts()}
    command = "!review 1" if explicit_page else "!review"
    if ui:
        await ui.send(command, topic)
    else:
        await mm.post(command, topic)

    async def reviewed():
        for p in await mm.posts():
            if (
                p["user_id"] == mm.bot
                and p["root_id"] == topic
                and p["id"] not in previous
                and p["props"].get("ghostco_kind") == "review"
                and p["message"].startswith("変更と検査")
            ):
                return p
        return None

    reply = await until(reviewed, 16)
    require(reply["props"]["ghostco_room"] == channel and reply["props"]["ghostco_root"] == root)
    body = await dm_body(mm, reply)
    require("変更と検査　1/" in body)
    require(all(s in body for s in (diff, "QA 合格 " + refs[2])))
    review_choice(body, refs[1])
    print("PASS case number + private review of sealed diff and QA", flush=True)
    return reply


async def provision(mm):
    team = (await mm.api(f"/channels/{mm.public}"))["team_id"]
    speakers, tokens = {}, {}
    for role in ("Research", "Dev", "QA"):
        name = HANDLES[role]
        bot = await mm.api("/bots", {"username": name, "display_name": Names().name(role)})
        uid = bot["user_id"]
        require(bot["display_name"] == Names().name(role))
        token = (await mm.api(f"/users/{uid}/tokens", {"description": "lab only"}))["token"]
        me = await mm.api("/users/me", token=token)
        require(me["id"] == uid and me["username"] == name and me["is_bot"])
        await mm.api(f"/teams/{team}/members", {"team_id": team, "user_id": uid})
        speakers[role] = uid
        tokens[f"GHOSTCO_{role.upper()}_BOT_TOKEN"] = token

    await set_lab_avatars(mm, speakers)
    members = [mm.owner, mm.bot, *speakers.values(), mm.third]
    require(len(set(members)) == 6)
    room = await mm.api(
        "/channels",
        {"team_id": team, "name": "lab-office", "display_name": "開発室", "type": "P"},
    )
    channel = room["id"]
    for uid in members[1:]:
        await mm.api(f"/channels/{channel}/members", {"user_id": uid})
    actual = await mm.api(f"/channels/{channel}", token=mm.token)
    require(actual["type"] == "P" and actual["team_id"] == team)
    require({m["user_id"] for m in await mm.api(f"/channels/{channel}/members")} == set(members))
    return {"channel_id": channel, "type": "P", "members": members}, speakers, tokens


async def ready(mm, task):
    # A DM round trip proves the production socket is consuming events.
    probes = set()
    async with asyncio.timeout(20):
        for _ in range(10):
            if task.done():
                await task
                raise RuntimeError("early exit")
            probes.add((await mm.post("!help"))["id"])
            await asyncio.sleep(1)
            if any(p["user_id"] == mm.bot and p["root_id"] in probes for p in await mm.posts()):
                return
    raise TimeoutError


async def exercise(mm, settings, channel, speakers, qa, browser):
    ledger = Ledger(settings.ledger)
    baseline = {p["id"] for p in await mm.posts()}
    root = (await mm.post(REQUEST, channel=channel))["id"]
    original = await mm.api(f"/posts/{root}")
    require(
        original["user_id"] == mm.owner
        and original["message"] == REQUEST
        and not original["root_id"]
    )
    scope = Scope(mm.site, mm.owner, channel, root)

    seen = set()

    async def private(prefix):
        async def read():
            for p in await mm.posts():
                if p["id"] in baseline or p["user_id"] != mm.bot:
                    continue
                if not p["root_id"] or p["id"] in seen:
                    continue
                seen.add(p["id"])
                body = await dm_body(mm, p)
                if body.startswith(prefix):
                    return p, body
            return None

        return await until(read, 90)

    async def completion(previous=()):
        async def read():
            posts = [
                p
                for p in reversed(await mm.posts(channel))
                if not p["type"]
                and p["user_id"] not in (mm.owner, mm.third)
                and p["id"] not in previous
            ]
            if posts and posts[-1]["user_id"] == mm.bot and "**完了**" in posts[-1]["message"]:
                return posts
            return None

        return await until(read, 15)

    prompt, _ = await private("承認待ち　Dev ")
    topic = prompt["root_id"]
    require(topic and topic != root)
    parent = await mm.api(f"/posts/{topic}")
    require(parent["channel_id"] == mm.dm and parent["user_id"] == mm.bot and not parent["root_id"])
    dev = await checked_vote(mm, prompt, DEV)
    require(ledger.latest(scope).state == "WAITING")
    (work,) = (settings.home / "cases").glob("case-*/Dev-*/settings.json")
    require(work.read_bytes() == INITIAL)
    await mm.post("!approve " + dev, topic)
    prompt, _ = await private("承認待ち　QA ")
    require(prompt["root_id"] == topic)
    vote = await checked_vote(mm, prompt, qa)
    _, terms = await approval_files(mm, prompt)
    require("読み取り専用" in terms)
    job = ledger.latest(scope)
    require(vote != dev and job.state == "WAITING")
    require(ledger.artifacts(job.job_id)[1] in terms)
    await mm.post("!approve " + vote, topic)
    result, report_text = await private("DONE　J-" + job.job_id)
    require(result["root_id"] == topic)
    refs = ledger.artifacts(job.job_id)
    require(
        len(refs) == 3
        and all(s in report_text for s in (*refs, FINDING, SUMMARY, "LOGIN_TIMEOUT　DONE"))
    )
    report = review(settings.home, job.job_id, refs[1], require_submitted=True)
    require("合格 " + refs[2] in report and '+{"login_timeout_seconds":30}' in report)
    posts = await completion()
    require([p["user_id"] for p in posts if p["user_id"] != mm.bot] == list(speakers.values()))
    require(len(browser.questions) == 1)
    require(ledger.get(job.job_id).state == "DONE")

    forbidden = (
        dev,
        vote,
        topic,
        *refs,
        job.job_id,
        FINDING,
        SUMMARY,
        "30秒",
        "1秒",
        "LOGIN_TIMEOUT",
        "settings.json",
        "login_timeout_seconds",
        "pathlib",
        "write_text",
        "!approve",
        "!reject",
        "確認番号",
        "J-",
        "http",
        "```",
        "合格",
        "DONE",
    )

    def check_room(items):
        for p in items:
            require(p["root_id"] == root and not p["edit_at"] and not p["delete_at"])
            require(not p.get("file_ids") and not p.get("props", {}).get("attachments"))
            text = unicodedata.normalize("NFKC", p["message"])
            require(not any(word in text for word in forbidden))
            require(not re.search(r"[a-z0-9]{26}|[a-f0-9]{8}", text))

    check_room(posts)
    reviewed = await request_review(mm, channel, root, topic, refs, '+{"login_timeout_seconds":30}')
    if destination := os.environ.get("GHOSTCO_SCREEN_DIR"):
        from tools.lab_office_screen import capture

        await capture(mm, channel, root, Path(destination), speakers=speakers)

    await mm.post("!adopt " + review_choice(await dm_body(mm, reviewed), refs[1]), topic)
    recorded, decision = await private("採用を記録しました。")
    require(recorded["root_id"] == topic and "未反映" in decision and refs[1] in decision)
    with closing(sqlite3.connect(settings.ledger.as_uri() + "?mode=ro", uri=True)) as db:
        require(
            db.execute("SELECT job_id,patch_ref,qa_ref,choice FROM patch_decisions").fetchall()
            == [(job.job_id, refs[1], refs[2], "adopt")]
        )
    print("PASS adopt decision bound to exact QA revision without applying", flush=True)

    # Replies preserve the sole visible root. The owner request is a barrier
    # after the guest event on the same coordinator WebSocket.
    before = {p["id"] for p in posts}
    await mm.post("@all 第三者の依頼です。", root, channel, mm.other)
    barrier = (await mm.post("!help"))["id"]

    async def acknowledged():
        return any(p["root_id"] == barrier and p["user_id"] == mm.bot for p in await mm.posts())

    await until(acknowledged, 15)
    baseline.update(p["id"] for p in await mm.posts() if p["root_id"] == barrier)
    require(ledger.latest(scope).job_id == job.job_id)
    require(
        {
            p["id"]
            for p in await mm.posts(channel)
            if not p["type"] and p["user_id"] not in (mm.owner, mm.third)
        }
        == before
    )
    await mm.post(INDIVIDUAL, root, channel)
    more = await completion(before)
    check_room(more)
    require([p["user_id"] for p in more if p["user_id"] != mm.bot] == [speakers["Research"]])
    require(len(browser.questions) == 2 and "再現条件だけ" in browser.questions[-1])
    second = ledger.latest(scope)
    require(second.job_id != job.job_id and second.state == "DONE")
    individual, finding = await private("DONE　J-" + second.job_id)
    require(individual["root_id"] == topic and FINDING in finding)
    before.update(p["id"] for p in more)
    await mm.post("@しおり、待機時間を再確認して", root, channel)
    kana = await completion(before)
    check_room(kana)
    require([p["user_id"] for p in kana if p["user_id"] != mm.bot] == [speakers["Research"]])
    require(len(browser.questions) == 3 and "再確認" in browser.questions[-1])
    third = ledger.latest(scope)
    require(third.job_id not in (job.job_id, second.job_id) and third.state == "DONE")
    kana_result, finding = await private("DONE　J-" + third.job_id)
    require(kana_result["root_id"] == topic and FINDING in finding)
    private_posts = [
        p for p in await mm.posts() if p["user_id"] == mm.bot and p["id"] not in baseline
    ]
    require(sum("!approve " in p["message"] for p in private_posts) == 2)
    require(all(p["id"] == topic or p["root_id"] == topic for p in private_posts))
    with closing(sqlite3.connect(settings.ledger.as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("SELECT count(*) FROM jobs").fetchone() == (3,))
        rows = db.execute(
            "SELECT job_id,run_id,step,decision FROM approvals ORDER BY step"
        ).fetchall()
    require(
        [(j, step, d) for j, _, step, d in rows] == [(job.job_id, i, "APPROVE") for i in (2, 3)]
    )
    require(rows[0][1] != rows[1][1])
    require((settings.workspace / "settings.json").read_bytes() == INITIAL)
    require({p.name for p in settings.workspace.iterdir()} == {".git", "settings.json"})


async def run(mm, folder):
    repo, roster, checks = fixture(folder)
    home = folder / "state"
    home.mkdir(mode=0o700)
    ModelConfig("http://127.0.0.1:1", "scripted-lab").save(home)
    room, speakers, tokens = await provision(mm)
    rooms_path = folder / "rooms.json"
    rooms_path.write_text(json.dumps({"rooms": [room], "speakers": speakers}), encoding="utf-8")
    env = dict(mm.cli_env(), GHOSTCO_HOME=str(home), GHOSTCO_WORKSPACE=str(repo), **tokens)
    browser = FakeBrowser(home)
    script = iter([Proposal("待機時間を変更します。", DEV), Proposal(SUMMARY)])

    async def propose(self, instructions, messages, **options):
        return next(script)

    with (
        patch.dict(os.environ, env),
        patch.object(Model, "propose", propose),
        patch.object(router, "Browser", return_value=browser),
    ):
        settings = Settings.environment()
        with cli.transport_tokens() as credentials:
            require(
                not set(tokens).intersection(os.environ)
                and "GHOSTCO_MM_BOT_TOKEN" not in os.environ
            )
            task = asyncio.create_task(
                cli.serve(
                    settings, (roster, checks), office_path=rooms_path, speaker_tokens=credentials
                )
            )
            try:
                await ready(mm, task)
                await exercise(
                    mm,
                    settings,
                    room["channel_id"],
                    speakers,
                    json.loads(checks.read_bytes())["LOGIN_TIMEOUT"],
                    browser,
                )
                await exercise_owner_desk(
                    mm, room["channel_id"], speakers, settings=settings, browser=browser
                )
                require(next(script, None) is None and not task.done())
            finally:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)


async def main():
    require(sys.platform == "linux" and os.geteuid() != 0)
    docker("pull", IMAGE, timeout=180)
    with tempfile.TemporaryDirectory(prefix="speakers-lab-") as folder:
        async with lab() as mm, asyncio.timeout(420):
            from tools.lab_harnesses import exercise as exercise_harnesses

            await run(mm, Path(folder).resolve())
            await exercise_harnesses(mm, Path(folder).resolve() / "harnesses")
    print(
        "PASS speakers scripted_model=true role_bots=3 private_votes=2 research_only=true kana_mention=true guest_ignored=true original_unchanged=true"
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - redact lab messages and tokens
        lines = [
            f"{Path(f.filename).stem}@{f.lineno}"
            for f in traceback.extract_tb(exc.__traceback__)
            if Path(f.filename).parent == Path(__file__).parent
        ]
        raise SystemExit(f"FAIL speakers {type(exc).__name__} at {lines}") from None
