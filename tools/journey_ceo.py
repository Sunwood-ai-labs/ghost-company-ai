"""CE-01..03 on a disposable lab. Caller supplies provision's tokens via patch.dict."""

import asyncio
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from unittest.mock import patch

from playwright.async_api import Error as PlaywrightError

from ghostco import cli, router
from ghostco.config import Settings
from ghostco.ledger import Ledger, Scope
from ghostco.model import Model, ModelConfig, Proposal
from ghostco.review import review
from tools.acceptance import require
from tools.drive_evidence import approval_files, checked_vote, record
from tools.lab_crew import QA
from tools.lab_office import until
from tools.lab_office_screen import _shot
from tools.lab_speakers import FINDING, FakeBrowser, ready, request_review
from tools.lab_team import INITIAL, fixture
from tools.lab_touch import phone

REQUEST = "＠タクミ、資料で待ち時間を確認し、timeout.txt に秒数だけを改行なしで書いて検査までお願い"
QUESTION = "ログインの待ち時間の根拠を確認して"
DEV = "from pathlib import Path\nPath('timeout.txt').write_bytes(b'30')\n"
INVALID = "このスレッドに有効な確認番号がありません"
SUMMARY = "timeout.txt に30秒の値を改行なしで記録しました。"


async def _capture(ui, mm, output, name, tickets):
    # Mask only synthetic vote strings, then restore the exact text before continuing.
    page = ui.page
    if name != "02-answer":
        require(not await page.locator("section.gc-library:visible").count())
    restore = await page.evaluate_handle(
        """tickets => {
        const saved = [];
        const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let i=0; i<50000 && walk.nextNode(); i++) {
            const n = walk.currentNode;
            const old = n.data;
            const masked = tickets.reduce((s,t) => s.replaceAll(t,'XXXXXXXX'),old);
            if (old !== masked) { saved.push([n,old]); n.data = masked; }
        }
        return () => { for (const [n,s] of saved) n.data = s; };
    }""",
        tickets,
    )
    try:
        body = await page.locator("body").inner_text()
        require(not any(t in body for t in tickets))
        require(not re.search(r"!(?:approve|reject)\s+[a-f0-9]{8}", body))
        await _shot(page, mm, output / f"ce-{name}.png")
    finally:
        await restore.evaluate("restore => restore()")
        await restore.dispose()


async def _journey(mm, cfg, channel, speakers, output, docs, ui):
    ledger = Ledger(cfg.ledger)
    tickets = []
    cases = []
    start = time.monotonic()

    def job(root):
        return ledger.latest(Scope(mm.site, mm.owner, channel, root))

    def mark(label):
        print(f"CE {label} elapsed={time.monotonic() - start:.1f}s", flush=True)

    def counts(expected):
        with closing(sqlite3.connect(cfg.ledger.as_uri() + "?mode=ro", uri=True)) as db:
            require(db.execute("SELECT count(*) FROM jobs").fetchone()[0] == expected)

    def runs(j, decisions):
        with closing(sqlite3.connect(cfg.ledger.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute(
                "SELECT run_id, decision FROM approvals WHERE job_id=? ORDER BY rowid", (j.job_id,)
            ).fetchall()
        require([d for _, d in rows] == decisions)
        with closing(
            sqlite3.connect((cfg.home / "host" / "host.sqlite3").as_uri() + "?mode=ro", uri=True)
        ) as db:
            for rid, d in rows:
                result = db.execute("SELECT state FROM receipts WHERE run_id=?", (rid,)).fetchall()
                require(result == ([("DONE",)] if d else []))

    async def details(post, kind):
        props = post["props"]
        require(props.get("ghostco_kind") == kind and props.get("ghostco_drive"))
        message = post["message"]
        require(0 < len(message) <= 1000 and "```" not in message and "~~~" not in message)
        body = await record(mm, post)
        require(body and body != message)
        if kind == "result":
            caption = "作業が完了しました。"
            if "本人の判断" in body:
                caption += "修正案は未反映です。!review で差分を確認できます。"
            require(message == caption and body.startswith("DONE　J-"))
        return body

    async def reply(root, word, *, room=False, topic=None, kind=None):
        async def read():
            hits = []
            for p in await mm.posts(channel if room else mm.dm):
                if p["user_id"] != mm.bot:
                    continue
                message = p["message"]
                if room:
                    if p["root_id"] != root or word not in message:
                        continue
                elif p["props"].get("ghostco_root") != root or not p["root_id"]:
                    continue
                else:
                    if kind:
                        if p["props"].get("ghostco_kind") != kind:
                            continue
                        require((await details(p, kind)).startswith(word))
                    elif word not in message:
                        continue
                    require(p["props"]["ghostco_room"] == channel)
                    require(not topic or topic == p["root_id"])
                    require("```" not in message and "~~~" not in message)
                    if word.startswith("承認待ち"):
                        require(
                            message.startswith(word)
                            and p["props"].get("ghostco_kind") == "approval"
                        )
                require(not p["edit_at"] and not p["delete_at"])
                hits.append(p)
            require(len(hits) <= 1)
            if hits and word.startswith("承認待ち") and job(root).delivery_kind != "approval":
                return None
            return hits[0] if hits else None

        return await until(read, 30)

    async def audit(root, topic, roles):
        done = await reply(root, "**完了**", room=True)
        j = job(root)
        require(j.state == "DONE")
        await reply(root, "DONE　J-" + j.job_id, topic=topic, kind="result")
        progress = []
        for post in reversed(await mm.posts(mm.dm)):
            props = post["props"]
            if post["user_id"] != mm.bot or post["root_id"] != topic:
                continue
            matched = re.match(r"^(Research|Dev|QA) が", post["message"])
            if matched:
                require(props.get("ghostco_root") == root and props.get("ghostco_room") == channel)
                require(not post["edit_at"] and not post["delete_at"])
                require(not props.get("ghostco_kind") and "ghostco_drive" not in props)
                body = await record(mm, post)
                require(
                    "担当 " in body and not re.search("[a-f0-9]{24,}", body) and len(body) <= 120
                )
                progress.append(matched[1])
        require(tuple(progress) == roles)
        parent = await mm.api(f"/posts/{topic}")
        require(
            parent["channel_id"] == mm.dm and parent["user_id"] == mm.bot and not parent["root_id"]
        )
        number = router._ticket(Scope(mm.site, mm.owner, channel, root))
        require(number in parent["message"] and number in done["message"])
        posts = [p for p in reversed(await mm.posts(channel)) if p["root_id"] == root]
        require(
            [p["user_id"] for p in posts if p["user_id"] != mm.bot] == [speakers[k] for k in roles]
        )
        for p in posts:
            require(not p.get("file_ids") and not p["props"].get("ghostco_drive"))
            text = p["message"].replace(number, "")
            require(
                not any(
                    x in text
                    for x in (
                        *tickets,
                        *ledger.artifacts(j.job_id),
                        j.job_id,
                        topic,
                        "30",
                        "timeout.txt",
                        "!approve",
                        "!reject",
                        "~~~",
                        "```",
                        "http",
                        FINDING,
                        SUMMARY,
                    )
                )
            )
        return j

    async def fix(old=None):
        tag = "03" if old else "01"
        prior = set((cfg.home / "cases").glob("case-*/Dev-*"))
        await ui.open(room=True)
        root = await ui.send(REQUEST, channel=channel)
        dev = await reply(root, "承認待ち　Dev ")
        topic = dev["root_id"]
        token = await checked_vote(mm, dev, DEV)
        _, terms = await approval_files(mm, dev)
        tickets.append(token)
        require("変更可能" in terms and "期限" in terms + dev["message"])
        j = job(root)
        # FakeBrowser supplies the finding directly, without a Model.read call.
        require(j.state == "WAITING" and j.step == 2 and j.calls == 1)
        counts(len(cases) + 1)
        runs(j, [None])
        (work,) = set((cfg.home / "cases").glob("case-*/Dev-*")) - prior
        target = work / "timeout.txt"
        require(not target.exists() and (work / "settings.json").read_bytes() == INITIAL)
        if old:
            a, at, previous = old
            require(topic != at and a != root)
            await ui.open()
            await ui.thread(at)
            await ui.send("!approve " + token, at)
            invalid = await reply(a, INVALID, topic=at)
            await ui.visible(invalid, INVALID)
            require(job(a) == previous and job(root) == j and not target.exists())
            runs(j, [None])
            await _capture(ui, mm, output, "03-wrong", tickets)
            mark("03 wrong thread A unchanged B Dev pending")
            await ui.open(room=True)
        await ui.private(root, dev["id"])
        await ui.visible(dev, "!approve")
        if not old:
            await _capture(ui, mm, output, "01-dev", tickets)
        require(not target.exists() and job(root) == j)
        await ui.vote(topic, dev, token)
        prompt = await reply(root, "承認待ち　QA ", topic=topic)
        qa = await checked_vote(mm, prompt, QA)
        _, terms = await approval_files(mm, prompt)
        require(qa != token and "読み取り専用" in terms)
        tickets.append(qa)
        waiting = job(root)
        require(waiting.state == "WAITING" and waiting.run_id != j.run_id)
        refs = ledger.artifacts(j.job_id)
        require(len(refs) == 2 and refs[1] in terms and target.read_bytes() == b"30")
        runs(waiting, ["APPROVE", None])
        await ui.visible(prompt, "!approve")
        if old:
            await mm.post("!approve " + token, topic)
            invalid = await reply(root, INVALID, topic=topic)
            await ui.visible(invalid, INVALID)
            require(job(root) == waiting and job(a) == previous)
            runs(waiting, ["APPROVE", None])
            await _capture(ui, mm, output, "03-stale", tickets)
            mark("03 stale Dev rejected QA pending")
        else:
            await _capture(ui, mm, output, "01-qa", tickets)
        await ui.vote(topic, prompt, qa)
        outcome = await reply(root, "DONE　J-" + j.job_id, topic=topic, kind="result")
        await ui.visible(outcome, outcome["message"])
        result = await details(outcome, "result")
        final = await audit(root, topic, ("Research", "Dev", "QA"))
        runs(final, ["APPROVE", "APPROVE"])
        refs = ledger.artifacts(j.job_id)
        require(final.calls == 2 and len(refs) == 3 and "TIMEOUT　DONE" in result)
        diff = review(cfg.home, j.job_id, refs[1], require_submitted=True)
        require("合格 " + refs[2] in diff and "+30" in diff and "timeout.txt" in diff)
        require(target.read_bytes() == b"30" and not (cfg.workspace / "timeout.txt").exists())
        require((cfg.workspace / "settings.json").read_bytes() == INITIAL)
        if old:
            await ui.send("!status", topic)
            status = await reply(root, "J-" + j.job_id + " DONE", topic=topic, kind="status")
            await ui.visible(status, status["message"])
            require(await audit(a, at, ("Research", "Dev", "QA")) == previous)
            runs(previous, ["APPROVE", "APPROVE"])
        else:
            report = await request_review(mm, channel, root, topic, refs, "+30", ui=ui)
            await ui.visible(report, "変更と検査")
            require("QA 合格" in await details(report, "review"))
        cases.append((root, topic, final))
        mark(tag + " Dev=1 QA=1 DONE")

    counts(0)
    await fix()
    await ui.open(room=True)
    bad = await ui.send("＠シオリ、＠ミオ " + QUESTION, channel=channel)
    guide = await reply(bad, "依頼の書き方", room=True)
    await ui.thread(bad)
    require("登録資料を調査" in await ui.visible(guide, "依頼の書き方"))
    await _capture(ui, mm, output, "02-guide", tickets)
    require(job(bad) is None and len(docs.questions) == 1)
    counts(1)
    await ui.open(room=True)
    root = await ui.send("＠シオリ、" + QUESTION, channel=channel)
    answer = await reply(root, "DONE　J-", kind="result")
    topic = answer["root_id"]
    j = await audit(root, topic, ("Research",))
    await ui.private(root, answer["id"])
    await ui.visible(answer, answer["message"])
    result = await details(answer, "result")
    require(FINDING in result)
    async with ui.preview(answer, result):
        await _capture(ui, mm, output, "02-answer", tickets)
    runs(j, [])
    require(len(docs.questions) == 2)
    cases.append((root, topic, j))
    mark("02 help jobs=0 Research=1 Dev=0 QA=0")
    await fix(cases[0])
    counts(3)
    require(len(docs.questions) == 3 and len({t for _, t, _ in cases}) == 3)
    require([p["id"] for p in await mm.posts(channel) if p["root_id"] == bad] == [guide["id"]])
    for r, t, final_job in cases:
        require(job(r) == final_job)
        await reply(r, "DONE　J-" + final_job.job_id, topic=t, kind="result")
        await reply(r, "**完了**", room=True)
    with closing(
        sqlite3.connect((cfg.home / "host" / "host.sqlite3").as_uri() + "?mode=ro", uri=True)
    ) as db:
        require(db.execute("SELECT count(*) FROM receipts").fetchone() == (4,))


async def exercise(mm, folder, room, speakers, output):
    async with asyncio.timeout(180):
        repo, roster, _ = fixture(folder)
        home = folder / "state"
        home.mkdir(mode=0o700)
        ModelConfig("http://127.0.0.1:1", "scripted-lab").save(home)
        office = folder / "office.json"
        office.write_text(json.dumps({"rooms": [room], "speakers": speakers}), encoding="utf-8")
        checks = folder / "checks.json"
        checks.write_text(json.dumps({"TIMEOUT": QA}), encoding="utf-8")
        env = dict(mm.cli_env(), GHOSTCO_HOME=str(home), GHOSTCO_WORKSPACE=str(repo))
        docs = FakeBrowser(home)
        script = iter([Proposal("待ち時間を記録します。", DEV), Proposal(SUMMARY)] * 2)

        async def propose(self, instructions, messages, **options):
            return next(script)

        with (
            patch.dict(os.environ, env),
            patch.object(Model, "propose", propose),
            patch.object(router, "Browser", return_value=docs),
        ):
            cfg = Settings.environment()
            with cli.transport_tokens() as credentials:
                require(all(credentials.values()))
                task = asyncio.create_task(
                    cli.serve(cfg, (roster, checks), office_path=office, speaker_tokens=credentials)
                )
                try:
                    await ready(mm, task)
                    async with phone(mm) as ui:
                        await _journey(mm, cfg, room["channel_id"], speakers, output, docs, ui)
                    require(next(script, None) is None and not task.done())
                except PlaywrightError as exc:
                    raise RuntimeError("CE journey failed: " + type(exc).__name__) from None
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
