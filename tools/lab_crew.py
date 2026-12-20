"""Real Japanese mention, HTTPS document, model-written patch and separate QA approval."""

import asyncio
import json
import os
import re
import sys
import tempfile
import traceback
from pathlib import Path
from unittest.mock import patch

from ghostco import cli
from ghostco.browser.engine import Engine
from ghostco.config import Settings
from ghostco.host import IMAGE
from ghostco.ledger import Ledger, Scope
from ghostco.model import ModelConfig
from ghostco.review import review
from tools.acceptance import approval, require
from tools.lab_inference import MODEL, completions, ollama, phase
from tools.lab_mattermost import docker, lab
from tools.lab_natural import vote_for
from tools.lab_office import until
from tools.lab_speakers import provision, ready, request_review
from tools.lab_team import INITIAL, document, fixture
from tools.lab_touch import phone

REQUEST = (
    "@all 登録資料でログインの待機時間を確認し、timeout.txt に「30」とだけ書いてください。"
    "UTF-8、末尾の改行なし。この1件で修正を終え、QAに検査を引き継いでください。"
)
QA = "from pathlib import Path\nassert Path('timeout.txt').read_bytes() == b'30'\n"


async def exercise(mm, cfg, channel, speakers, ui):
    ledger = Ledger(cfg.ledger)
    seen = {p["id"] for p in await mm.posts()}
    await ui.open(room=True)
    root = await ui.send(REQUEST, channel=channel)
    phase("request submitted from the channel composer")
    await ui.capture("request")
    scope = Scope(mm.site, mm.owner, channel, root)
    topic = None

    async def receive(prefix):
        async def read():
            nonlocal topic
            for post in reversed(await mm.posts()):
                if post["user_id"] != mm.bot or post["id"] in seen:
                    continue
                seen.add(post["id"])
                require(
                    post["channel_id"] == mm.dm
                    and not post["edit_at"]
                    and not post["delete_at"]
                    and not post["type"]
                )
                if not post["root_id"]:
                    require(topic is None)
                    topic = post["id"]
                    continue
                require(topic and post["root_id"] == topic)
                text = post["message"]
                if text.startswith("```\n" + prefix):
                    return post
                if "!approve " in text or re.match(
                    r"^```\n(FAILED|CANCELLED|EXPIRED|UNKNOWN|DONE)　J-", text
                ):
                    job = ledger.latest(scope)
                    phase(
                        f"unexpected state={job.state} step={job.step} calls={job.calls} artifacts={len(ledger.artifacts(job.job_id))}"
                    )
                    raise ValueError("unexpected transition")
            return None

        return await until(read, 125)

    phase("CEO Japanese request without code; Research and Dev")
    dev_prompt = await receive("承認待ち　Dev ")
    dev = vote_for(dev_prompt["message"], crew=True)
    job = ledger.latest(scope)
    require(job.state == "WAITING" and job.step == 2 and job.calls == 2)
    (work,) = (cfg.home / "cases").glob("case-*/Dev-*")
    require(
        (work / "settings.json").read_bytes() == INITIAL and not (work / "timeout.txt").exists()
    )
    phase("generated Dev program matches isolated write allowlist")
    await ui.private(root, dev_prompt["id"])
    await ui.vote(topic, dev_prompt, dev)
    prompt = await receive("承認待ち　QA ")
    qa = approval(prompt["message"], QA)
    require(qa != dev and "読み取り専用" in prompt["message"])
    refs = ledger.artifacts(job.job_id)
    require(len(refs) == 2 and refs[1] in prompt["message"])
    require((work / "timeout.txt").read_bytes() == b"30")
    require(ledger.get(job.job_id).state == "WAITING")
    phase("sealed patch verified before separate QA vote")
    await ui.vote(topic, prompt, qa)
    outcome = await receive("DONE　J-" + job.job_id)
    result = outcome["message"]
    await ui.visible(outcome, "DONE")
    refs = ledger.artifacts(job.job_id)
    require(len(refs) == 3 and all(x in result for x in (*refs, "TIMEOUT　DONE", "本人の判断")))
    final = ledger.get(job.job_id)
    require(final.state == "DONE" and final.calls == 3)
    diff = review(cfg.home, job.job_id, refs[1], require_submitted=True)
    require("合格 " + refs[2] in diff and "timeout.txt" in diff and "+30" in diff)
    require((cfg.workspace / "settings.json").read_bytes() == INITIAL)
    require({p.name for p in cfg.workspace.iterdir()} == {".git", "settings.json"})

    async def finished():
        posts = [p for p in reversed(await mm.posts(channel)) if p["root_id"] == root]
        if posts and "**完了**" in posts[-1]["message"]:
            return posts
        return None

    posts = await until(finished, 15)
    require(
        [p["user_id"] for p in posts]
        == [speakers["Research"], speakers["Dev"], mm.bot, speakers["QA"], mm.bot, mm.bot]
    )
    for post in posts:
        require(not post["edit_at"] and not post["delete_at"] and not post.get("file_ids"))
        # An opaque ticket can randomly contain the two digits from the private file.
        require("30" not in re.sub(r"\bG-[A-F0-9]{4}-[A-F0-9]{4}\b", "", post["message"]))
        require(
            not any(
                s in post["message"]
                for s in (
                    dev,
                    qa,
                    topic,
                    *refs,
                    job.job_id,
                    "!approve",
                    "!reject",
                    "timeout.txt",
                    "```",
                    "http",
                )
            )
        )
    reply = await request_review(mm, channel, root, topic, refs, "+30", ui=ui)
    rendered = await ui.visible(reply, "変更と検査")
    require("+30" in rendered and "QA 合格" in rendered)
    phase("touch review visible with +30 and independent QA")
    await ui.capture("review")
    # The room opens the most recent eligible DM reply. Verify the diff first,
    # then send !usage and verify that the same case now opens the usage report.
    if dest := os.getenv("GHOSTCO_SCREEN_DIR"):
        from tools.lab_office_screen import capture

        await capture(mm, channel, root, Path(dest), speakers=speakers)
    await ui.send("!usage", topic)
    receipt = await receive("モデル呼び出し")
    tally = await ui.visible(receipt, "モデル呼び出し")
    n, rows = ledger.call_history(job.job_id)
    require(n == 3 and [r["role"] for r in rows] == ["research", "dev", "dev"])
    require("合計3回" in tally and "research 1回" in tally and "dev 2回" in tally)
    for role in ("research", "dev"):
        recorded = [r for r in rows if r["role"] == role]
        require(
            all(
                r["outcome"] == "success" and r["input_tokens"] and r["output_tokens"]
                for r in recorded
            )
        )
        for key, caption in (("input_tokens", "入力"), ("output_tokens", "出力")):
            require(f"{caption}{sum(r[key] for r in recorded)} token" in receipt["message"])
    require(
        receipt["props"]["ghostco_root"] == root and receipt["props"]["ghostco_room"] == channel
    )
    await ui.capture("usage")
    phase("matched three-role usage in the original owner thread")
    await ui.page.goto(
        f"{mm.site}/labteam/pl/{posts[-1]['id']}", wait_until="domcontentloaded", timeout=18000
    )
    await ui.page.locator("#threadViewerScrollContainer .gc-private-open:visible").first.wait_for(
        timeout=12500
    )
    await ui.dismiss()
    await ui.page.locator("#sbrSearchFormContainer .gc-pocket").tap()
    dialog = ui.page.locator("#gc-workspace[open]")
    await dialog.locator('[data-go="desk"]').tap()
    async with ui.page.expect_request(f"{mm.site}/labteam/pl/{receipt['id']}", timeout=10000):
        await dialog.locator('[data-private="case"]').tap()
    await ui.page.locator("#reply_textbox:visible").wait_for(timeout=12000)
    await ui.visible(receipt, "モデル呼び出し")
    phase("tapped Owner tools and returned to the same private usage report")


async def run(mm, folder, endpoint):
    repo, roster, _ = fixture(folder)
    home = folder / "state"
    home.mkdir(mode=0o700)
    Engine(home).save("public", "", True)
    ModelConfig(endpoint, MODEL).save(home)
    checks = folder / "checks.json"
    checks.write_text(json.dumps({"TIMEOUT": QA}), encoding="utf-8")
    room, speakers, tokens = await provision(mm)
    office = folder / "office.json"
    office.write_text(json.dumps({"rooms": [room], "speakers": speakers}), encoding="utf-8")
    env = dict(mm.cli_env(), GHOSTCO_HOME=str(home), GHOSTCO_WORKSPACE=str(repo), **tokens)
    with patch.dict(os.environ, env):
        settings = Settings.environment()
        with cli.transport_tokens() as credentials:
            task = asyncio.create_task(
                cli.serve(
                    settings, (roster, checks), office_path=office, speaker_tokens=credentials
                )
            )
            try:
                await ready(mm, task)
                async with document(folder) as visits, phone(mm) as ui:
                    await exercise(mm, settings, room["channel_id"], speakers, ui)
                    require(visits == ["/observations"])
                require(not task.done())
            finally:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)


async def main():
    require(sys.platform == "linux" and os.geteuid() != 0)
    docker("pull", IMAGE, timeout=180)
    with tempfile.TemporaryDirectory(prefix="crew-") as folder, ollama() as (cid, endpoint):
        async with lab() as mm, asyncio.timeout(540):
            await run(mm, Path(folder).resolve(), endpoint)
            require(completions(cid) == 3)
    print(
        f"PASS crew {MODEL} touch=390x844 browser_posts=5 owner_code=false role_bots=3 model_calls=3 https_reads=1 private_votes=2 sealed_refs=3 original_unchanged=true"
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - no private messages, account details or tokens
        frames = [
            (Path(f.filename).name, f.lineno)
            for f in traceback.extract_tb(exc.__traceback__)
            if Path(f.filename).name.startswith("lab_")
        ]
        raise SystemExit(f"FAIL crew {type(exc).__name__} at {frames}") from None
