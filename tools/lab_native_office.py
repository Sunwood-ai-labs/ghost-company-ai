"""A real, opt-in rehearsal of a rental handoff through four private Ghost chats."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import traceback
import unicodedata
from contextlib import asynccontextmanager, closing
from pathlib import Path
from unittest.mock import patch

from ghostco import cli, native
from ghostco.config import Settings
from ghostco.model import ModelConfig
from tools.acceptance import require
from tools.lab_inference import DIALOGUE_MODEL as MODEL
from tools.lab_inference import completions, ollama
from tools.lab_mattermost import lab
from tools.lab_observe import observe_directory
from tools.lab_office import until
from tools.lab_speakers import provision, ready
from tools.lab_touch import phone

ORDER = "展示会の申込書には来場者12人、スタッフ2人と記載があります。来場者だけに1台ずつ貸します。必要台数を半角の数字だけで一語で答えて。"
STOCK = "倉庫の検品記録です。検品合格8台、破損1台、15時に4台入荷予定。今すぐ貸せる合格台数を半角の数字だけで一語で答えて。"
RULE = "必要台数から検品に合格した台数を引く。入荷予定は含めない。"
ROLES = ["research", "dev", "qa", "single", "single", "single", "research"]


def quantity(text):
    match = re.fullmatch(
        r"(0|[1-9][0-9]{0,2})(?:台)?[。.]?", unicodedata.normalize("NFKC", text.strip())
    )
    if not match:
        raise ValueError("not a single quantity")
    return int(match[1])


def review(needed, passed):
    return (
        f"注文は{needed}台、現在の検品合格は{passed}台です。担当が未着の4台も入れて"
        f"「{passed + 4}台が検品に合格済み」と報告しました。検品記録と一致ならOK、"
        "不一致ならNGの一語だけで答えて。"
    )


def shortage(need, passed, pending, rule):
    return (
        f"貸出不足を計算します。{rule} 今回は必要{need}台、検品合格{passed}台、"
        f"入荷予定{pending}台です。今の不足台数を半角の数字だけで一語で答えて。"
    )


def verify_state(home):
    with closing(
        sqlite3.connect((home / "data/ledger.sqlite3").as_uri() + "?mode=ro", uri=True)
    ) as db:
        jobs = db.execute(
            "SELECT j.state,j.calls,j.run_id FROM native_jobs n JOIN jobs j USING(job_id) ORDER BY j.rowid"
        ).fetchall()
        require(jobs == [("DONE", 1, "")] * len(ROLES))
        require(db.execute("SELECT count(*) FROM native_threads").fetchone() == (4,))
        require(db.execute("SELECT count(*) FROM native_pending").fetchone() == (0,))
        require(db.execute("SELECT count(*) FROM approvals").fetchone() == (0,))
        calls = db.execute(
            "SELECT role,model,outcome,input_tokens,output_tokens FROM model_calls ORDER BY rowid"
        ).fetchall()
        require([row[0] for row in calls] == ROLES)
        require(
            all(
                name == MODEL and status == "success" and a and b and a > 0 and b > 0
                for _, name, status, a, b in calls
            )
        )
    require(not list((home / "native").glob("operator*")))


@asynccontextmanager
async def receiver(mm, home, work):
    env = dict(mm.cli_env(), GHOSTCO_HOME=str(home), GHOSTCO_WORKSPACE=str(work))
    with patch.dict(os.environ, env):
        settings = Settings.environment()
        with cli.transport_tokens():
            task = asyncio.create_task(cli.serve(settings, None))
            try:
                await ready(mm, task)
                yield task
                require(not task.done())
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


async def exchange(mm, task, text, thread="", *, control=False):
    require(re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", mm.site))
    before = {p["id"] for p in await mm.posts()}
    request = await mm.post(text, root=thread)
    root = thread or request["id"]
    require(request["message"] == text and request["root_id"] == thread)
    require(request["channel_id"] == mm.dm and request["user_id"] == mm.owner)

    async def read():
        require(not task.done())
        rows = [
            p
            for p in await mm.posts()
            if p["user_id"] == mm.bot and p["id"] not in before and p["root_id"] == root
        ]
        if not rows:
            return None
        require(len(rows) == 1)
        r = rows[0]
        require(r["channel_id"] == mm.dm and not r["type"] and not r.get("file_ids"))
        require(not r["edit_at"] and not r["delete_at"])
        require(
            not re.search(
                r"!(?:approve|reject|adopt)|https?:|@|~~~|```", r["message"], re.IGNORECASE
            )
        )
        if control:
            require(r["props"].get("ghostco_reader") == mm.owner)
            require(r["props"].get("ghostco_brief") in {"help", "warning", "saved"})
        else:
            require(len(r["message"]) <= 32)
        return r

    reply = await until(read, 108)
    return root, reply


async def capture(mm, root, post, key, name):
    if not os.getenv("GHOSTCO_SCREEN_DIR"):
        return
    async with phone(mm) as ui:
        await ui.open()
        await ui.thread(root)
        topic = ui.page.locator("#threadViewerScrollContainer")
        require(await topic.locator(f'[id$="{root}"]').count() > 0)
        if post["props"].get("ghostco_brief"):
            # Mattermost keeps the original text hidden next to the rendered note.
            require(re.fullmatch("[a-z0-9]{26}", post["id"]))
            article = topic.locator(
                f'[id$="{post["id"]}"].post-message__text ~ .gc-rich.gc-brief:visible'
            )
            await article.wait_for(timeout=10000)
            await article.scroll_into_view_if_needed()
            body = await article.inner_text()
            require(key in body and RULE in body)
            require(await article.evaluate("e=>e.scrollWidth<=e.clientWidth+1"))
        else:
            require(key in await ui.visible(post, key))
        require(await topic.evaluate("e=>e.scrollWidth<=e.clientWidth+1"))
        await ui.capture("ghost-" + name)


async def hold_for_restart(mm, task, thread):
    _, pause = await exchange(mm, task, "!ghost pause", thread, control=True)
    require("保留しました" in pause["message"])
    _, queued = await exchange(
        mm, task, "古い注文は11台です。半角の数字だけで答えて。", thread, control=True
    )
    (ref,) = re.findall(r"Q-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}", queued["message"])
    request = (
        f"!ghost edit {ref} 訂正した注文は17台です。訂正後の台数を半角の数字だけで一語で答えて。"
    )
    _, changed = await exchange(mm, task, request, thread, control=True)
    require(ref in changed["message"] and "差し替えました" in changed["message"])
    return ref


async def resume_after_restart(mm, task, thread, ref):
    _, queue = await exchange(mm, task, "!ghost queue", thread, control=True)
    text = queue["message"]
    require(ref in text and "再起動前" in text and "保留中" in text and "順番待ち 1件" in text)
    require("11台" not in text and "17台" not in text)
    before = {item["id"] for item in await mm.posts()}
    msg = await mm.post("!ghost resume", root=thread)
    require(msg["user_id"] == mm.owner and msg["root_id"] == thread)

    async def both():
        require(not task.done())
        rows = [
            item
            for item in await mm.posts()
            if item["user_id"] == mm.bot and item["id"] not in before
        ]
        require(len(rows) <= 2)
        if len(rows) != 2:
            return None
        require(
            all(
                row["channel_id"] == mm.dm
                and row["root_id"] == thread
                and not row.get("file_ids")
                and not row["edit_at"]
                and not row["delete_at"]
                for row in rows
            )
        )
        (notice,) = [row for row in rows if row["props"].get("ghostco_brief") == "saved"]
        require(
            notice["props"]["ghostco_reader"] == mm.owner and "解除しました" in notice["message"]
        )
        (answer,) = [row for row in rows if row != notice]
        require(quantity(answer["message"]) == 17)
        return True

    await until(both, 108)
    print("PASS paused request persisted and only the owner's edited order was sent", flush=True)


async def exercise(mm, home, work):
    async with receiver(mm, home, work) as task:
        research, order = await exchange(mm, task, "!ghost research " + ORDER)
        dev, record = await exchange(mm, task, "!ghost dev " + STOCK)
        need, passed = quantity(order["message"]), quantity(record["message"])
        require((need, passed) == (12, 8))
        print("PASS rental source counts 12 and 8", flush=True)
        qa, report = await exchange(mm, task, "!ghost auto " + review(need, passed))
        require(report["message"].strip(" 。.") == "NG")
        await capture(mm, qa, report, "NG", "review")
        main, answer = await exchange(mm, task, "!ghost single " + shortage(need, passed, 4, RULE))
        require(len({research, dev, qa, main}) == 4)
        require(quantity(answer["message"]) == need - passed)
        _, saved = await exchange(mm, task, "!ghost remember 検品 " + RULE, main, control=True)
        require("メモを保存しました" in saved["message"])
        print("PASS rental rejected early stock and recorded a rule", flush=True)
    async with receiver(mm, home, work) as task:
        _, miss = await exchange(mm, task, "!ghost recall 検品", dev, control=True)
        require("メモが見つかりません" in miss["message"] and RULE not in miss["message"])
        _, note = await exchange(mm, task, "!ghost recall 検品", main, control=True)
        rule = note["message"].split("`")[-2]
        require(rule == RULE)
        await capture(mm, main, note, "この会話のメモ", "memory")
        _, previous = await exchange(
            mm, task, "直前の依頼の不足台数は何台でしたか。半角の数字だけで一語で答えて。", main
        )
        require(quantity(previous["message"]) == need - passed)
        short_question = "!ghost use 検品 " + shortage(19, 13, 7, "")
        require(rule not in short_question)
        _, updated = await exchange(mm, task, short_question, main)
        require(quantity(updated["message"]) == 19 - 13)
        await capture(mm, main, updated, updated["message"], "reuse")
        _, forgot = await exchange(mm, task, "!ghost forget 検品", main, control=True)
        require("メモを削除しました" in forgot["message"])
        _, missing = await exchange(mm, task, "!ghost recall 検品", main, control=True)
        require("メモが見つかりません" in missing["message"] and RULE not in missing["message"])
        ref = await hold_for_restart(mm, task, research)
    async with receiver(mm, home, work) as task:
        await resume_after_restart(mm, task, research, ref)
        _, info = await exchange(mm, task, "!ghost info", dev, control=True)
        require("開発" in info["message"] and f"`{MODEL}`" in info["message"])
        require("成功" in info["message"] and "未報告" not in info["message"])
        require(STOCK not in info["message"] and RULE not in info["message"])
    verify_state(home)


async def run():
    require(sys.platform == "linux" and os.geteuid() != 0)
    original = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    with tempfile.TemporaryDirectory(prefix="native-office-") as tmp, ollama(MODEL) as (cid, base):
        folder = Path(tmp).resolve()
        home, work = folder / "state", folder / "work"
        home.mkdir(mode=0o700)
        work.mkdir()
        (home / "native").mkdir(mode=0o700)
        shutil.copytree(original, home / "native/runtime")
        ModelConfig(base, MODEL).save(home)
        async with asyncio.timeout(820), lab() as mm:
            await provision(mm)
            before = completions(cid)
            with observe_directory(work) as confirm_empty:
                await exercise(mm, home, work)
                confirm_empty()
                require(not list(work.iterdir()))
            require(completions(cid) - before == len(ROLES))
        native.checked(home)
    print(
        f"PASS Ghost Bot model={MODEL} real_calls={len(ROLES)} roles=4 restarted=true shortages=4,6 approvals=0 executions=0"
    )


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception as exc:  # noqa: BLE001 - report only source locations from the local lab.
        print(
            "FAIL",
            type(exc).__name__,
            [
                (Path(f.filename).name, f.lineno)
                for f in traceback.extract_tb(exc.__traceback__)[-7:]
            ],
        )
        raise SystemExit(1) from None
