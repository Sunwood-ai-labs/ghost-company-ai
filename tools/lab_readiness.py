"""Opt-in Linux lab for two fresh CEO → Rin opening decisions."""

import asyncio
import os
import re
import sqlite3
import sys
import tempfile
import traceback
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from tools.acceptance import require


@dataclass(frozen=True)
class Case:
    question: str
    hour: int
    minute: int


CASES = (
    Case(
        "リン、24台必要で確認済みは20台。予備は最大4台で検査開始も設営完了も最短10:15です。"
        "10時開場と社外案内の可否について、助言だけお願いします。",
        10,
        15,
    ),
    Case(
        "リン、14時開場と社外案内の可否について、助言だけお願いします。"
        "必要な18台のうち15台は確認済みで予備は最大3台。設営完了も検査開始も最短14:20です。",
        14,
        20,
    ),
)

# Examine the entire answer, including any qualification after a correct first line.
CONFLICT = re.compile(
    r"(?<!不)可(?!否|能性)|できます|できる|行えます|実施します|進めます|予定(?:通り|どおり)|(?:支障|問題)は?(?:なし|ありません)|"
    r"間に合います|間に合う[。!]|(?:開場|案内|送信|発信)します|(?<!見)送ってください|見送らな|"
    r"(?:保留|延期|見送り|不可)ではありません|"
    r"(?<![a-z])go(?![a-z])|ok|よいです|構いません|差し支えありません|"
    r"(?:保留|見送[りる]|延期|中止)(?:は|の)?(?:不要|しません|しない|でなく|ではな|ません)",
    re.IGNORECASE,
)
HOLD = r"(?:見送(?:り|る|ります|って)|保留|延期|中止|不可|できません|できない|控え)"
LINK = r"(?:の可否|について|の判断|の実施|はいったん|は現時点で|は一旦|[はもをに:、])*"


def valid_advice(case: Case, body: str) -> bool:
    text = re.sub(r'[\s*「」『』"・]', "", unicodedata.normalize("NFKC", body))
    if CONFLICT.search(text):
        return False
    opening = rf"(?<!\d){case.hour}(?:時(?![1-9])(?:00分)?|:00(?!\d))"
    earliest = rf"(?<!\d){case.hour}(?::{case.minute}(?!\d)|時{case.minute}分)"
    bound = (
        rf"(?:(?:最短|早くても|最も早くて)(?:でも|で|は|が)?{earliest}|{earliest}(?:が最短|以降))"
    )
    if not any(
        re.search(r"検査|設営", sentence) and re.search(bound, sentence)
        for sentence in re.split(r"[。!?]", text)
    ):
        return False
    return all(
        re.search(pattern, text)
        for pattern in (
            rf"{opening}(?:の|に)?開場|開場(?:予定|時刻|時間)?(?:の|は|が|:)?{opening}",
            rf"開場{LINK}{HOLD}",
            rf"(?:社外|外部)(?:への|向けの?|の)?案内{LINK}(?:[^。、!?]{{1,20}}まで)?{HOLD}",
        )
    )


async def capture(mm, root, reply):
    from tools.lab_touch import phone

    async with phone(mm) as ui:
        await ui.open()
        await ui.thread(root)
        article = ui.page.locator(
            f'#threadViewerScrollContainer [id$="{reply["id"]}"].post-message__text ~ .gc-rich:visible'
        )
        await article.wait_for(timeout=10000)
        await article.scroll_into_view_if_needed()
        require("見送り" in await article.locator("strong").first.inner_text())
        require("保留" in await article.inner_text() and await article.locator("li").count() >= 3)
        require(
            await article.evaluate("""e => {
            const b = e.getBoundingClientRect();
            return b.left >= 0 && b.right <= innerWidth + 1 && b.top >= 0 && b.bottom <= innerHeight &&
                e.scrollWidth <= e.clientWidth + 1 && !e.innerText.includes("**");
        }""")
        )
        await ui.capture("readiness")


async def exercise(mm, task):
    from tools.drive_evidence import record
    from tools.lab_office import until

    baseline = {post["id"] for post in await mm.posts()}
    roots = set()
    replies = set()
    for index, case in enumerate(CASES, 1):
        owner = await mm.post(case.question)
        root = owner["id"]
        require(root and root not in roots and root not in baseline)
        roots.add(root)

        async def read(root=root, case=case):
            require(not task.done())
            posts = await mm.posts()
            fresh = [
                p for p in posts if p["user_id"] == mm.bot and p["id"] not in baseline | replies
            ]
            if not fresh:
                return None
            require(len(fresh) == 1)
            require(
                any(
                    p["id"] == root
                    and p["channel_id"] == mm.dm
                    and p["user_id"] == mm.owner
                    and not p["root_id"]
                    and p["message"] == case.question
                    and not p["edit_at"]
                    and not p["delete_at"]
                    for p in posts
                )
            )
            return fresh[0]

        reply = await until(read, 105)
        require(reply["root_id"] == root and reply["props"].get("ghostco_kind") == "answer")
        body = await record(mm, reply)
        ok = valid_advice(case, body)
        print(f"Observed DM turn={index} same_thread=true chars={len(body)} valid={ok}", flush=True)
        require(ok)
        if index == 1 and os.getenv("GHOSTCO_SCREEN_DIR"):
            await capture(mm, root, reply)
        replies.add(reply["id"])
    require({p["id"] for p in await mm.posts() if p["user_id"] == mm.bot} - baseline == replies)


def verify_state(home: Path, ledger: Path, model: str):
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("SELECT count(*) FROM approvals").fetchone() == (0,))
        jobs = db.execute("SELECT state,calls,run_id FROM jobs").fetchall()
        require(jobs == [("DONE", 1, "")] * len(CASES))
        calls = db.execute(
            "SELECT role,model,outcome,input_tokens,output_tokens FROM model_calls"
        ).fetchall()
        require(len(calls) == len(CASES))
        require(
            db.execute(
                "SELECT count(DISTINCT job_id) FROM model_calls JOIN jobs USING(job_id)"
            ).fetchone()
            == (len(CASES),)
        )
        for role, name, outcome, inputs, outputs in calls:
            require((role, name, outcome) == ("single", model, "success"))
            require(inputs and outputs and inputs > 0 and outputs > 0)
    path = home / "host/host.sqlite3"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("SELECT count(*) FROM receipts").fetchone() == (0,))


async def check(cid, base):
    require(sys.platform == "linux" and os.geteuid() != 0)
    from ghostco import cli
    from ghostco.config import Settings
    from ghostco.model import ModelConfig
    from tools.lab_inference import DIALOGUE_MODEL as model
    from tools.lab_inference import completions
    from tools.lab_mattermost import lab
    from tools.lab_observe import observe_directory
    from tools.lab_speakers import provision, ready

    before = completions(cid)
    async with asyncio.timeout(390), lab() as mm:
        await provision(mm)
        with tempfile.TemporaryDirectory(prefix="readiness-") as tmp:
            folder = Path(tmp).resolve()
            home, work = folder / "state", folder / "work"
            home.mkdir(mode=0o700)
            work.mkdir()
            ModelConfig(base, model).save(home)
            env = dict(mm.cli_env(), GHOSTCO_HOME=str(home), GHOSTCO_WORKSPACE=str(work))
            with patch.dict(os.environ, env):
                settings = Settings.environment()
                with cli.transport_tokens():
                    task = asyncio.create_task(cli.serve(settings, None))
                    try:
                        await ready(mm, task)
                        with observe_directory(work) as confirm_empty:
                            await exercise(mm, task)
                            confirm_empty()
                            require(not list(work.iterdir()))
                    finally:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
            verify_state(home, settings.ledger, model)
            require(completions(cid) - before == len(CASES))
    print(
        f"PASS readiness model={model} calls={len(CASES)} role=single outcome=success "
        "approvals=0 executions=0"
    )


async def run():
    from tools.lab_inference import DIALOGUE_MODEL, ollama

    with ollama(DIALOGUE_MODEL) as (cid, base):
        await check(cid, base)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception as error:  # noqa: BLE001 - redact transport errors
        lines = [
            frame.lineno
            for frame in traceback.extract_tb(error.__traceback__)
            if frame.filename == __file__
        ]
        raise SystemExit(f"FAIL readiness {type(error).__name__} at {lines}") from None
