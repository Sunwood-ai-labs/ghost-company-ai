"""Real Japanese mention, HTTPS document, model-written patch and separate QA approval."""

import ast
import asyncio
import json
import os
import re
import subprocess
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
from tools.acceptance import require
from tools.drive_evidence import approval_files, checked_vote, review_choice
from tools.lab_inference import MODEL, completions, ollama, phase
from tools.lab_mattermost import docker, lab
from tools.lab_natural import CREW_ALLOWED
from tools.lab_office import until
from tools.lab_speakers import provision, ready, request_review
from tools.lab_team import INITIAL, dm_body, document, fixture, owner_reply
from tools.lab_touch import phone

REQUEST = (
    "@all 登録資料でログインの待機時間を確認し、timeout.txt に「30」とだけ書いてください。"
    "UTF-8、末尾の改行なし。この1件で修正を終え、QAに検査を引き継いでください。"
)
QA = "from pathlib import Path\nassert Path('timeout.txt').read_bytes() == b'30'\n"


def failure_cause(text: str) -> str:
    """Only a fixed category may leave the lab, never a message or approval ticket."""
    labels = (
        ("insufficient", "再現の根拠が不足"),
        ("handover", "引き継ぎ要約を確認できません"),
        ("provider", "モデルの接続先"),
        ("timeout", "時間内"),
        ("timeout", "時間または回数の上限"),
        ("scope", "担当の権限"),
        ("format", "応答形式"),
        ("syntax", "Pythonの構文を確認できません"),
        ("approval-storage", "実行原文と条件を本人用の資料に保管できず"),
        ("runtime", "処理を続行できません。接続先とローカルの実行環境"),
    )
    return next((key for key, marker in labels if marker in text), "other")


def code_shape(source: str) -> str:
    """Only syntax counts may leave the disposable lab when a vote is denied."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return "invalid-syntax"
    nodes = list(ast.walk(tree))
    return (
        f"statements={len(tree.body)} "
        f"imports={sum(isinstance(n, (ast.Import, ast.ImportFrom)) for n in nodes)} "
        f"calls={sum(isinstance(n, ast.Call) for n in nodes)} "
        f"with={sum(isinstance(n, ast.With) for n in nodes)}"
    )


def delivery_cli(cfg, job_id, revision, *, adopted):
    """Run the installed CLI with a temporary home and no chat credentials."""
    target = cfg.workspace.parent / "adopted"
    require(not target.exists() and not target.is_symlink())
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(cfg.workspace.parent),
        "GHOSTCO_HOME": str(cfg.home),
        "PYTHONUTF8": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }

    def run(*args):
        return subprocess.run(
            args,
            env=env,
            cwd=cfg.workspace,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            check=False,
            timeout=20,
        )

    def git(place, *args):
        result = run("git", "-C", str(place), *args)
        require(result.returncode == 0)
        return result.stdout.strip()

    original = git(cfg.workspace, "rev-parse", "HEAD")
    argv = (
        "ghostco",
        "prepare-delivery",
        "J-" + job_id,
        revision,
        "--workspace",
        str(cfg.workspace),
    )
    if adopted:
        preview = run(*argv)
        require(
            preview.returncode == 0 and revision.encode() in preview.stdout and not target.exists()
        )
    result = run(*argv, "--destination", str(target))
    require(git(cfg.workspace, "rev-parse", "HEAD") == original)
    require((cfg.workspace / "settings.json").read_bytes() == INITIAL)
    require(not git(cfg.workspace, "status", "--porcelain"))
    if not adopted:
        require(result.returncode == 2 and b"!adopt" in result.stderr and not target.exists())
        return
    require(result.returncode == 0 and revision.encode() in result.stdout)
    require(git(target, "rev-parse", "HEAD") == original)
    require(git(target, "branch", "--show-current").startswith(b"ghostco/"))
    require(git(target, "status", "--porcelain") == b"?? timeout.txt")
    require((target / "timeout.txt").read_bytes() == b"30")
    require(not (cfg.workspace / "timeout.txt").exists())


async def check_command(ui, post_id, original, *, instructions=False, capture=None):
    """Verify the exact owner reply or both instruction lines in one bot post."""
    require(re.fullmatch("[a-z0-9]{26}", post_id))
    body = ui.page.locator(
        f'#threadViewerScrollContainer [id$="{post_id}"] .post-message__text:visible'
    )
    commands = [original]
    if instructions:
        require(re.fullmatch(r"!approve [0-9a-f]{8}", original))
        commands.append(original.replace("!approve", "!reject"))
    await body.locator("strong.gc-chat-command").nth(len(commands) - 1).wait_for()
    await body.scroll_into_view_if_needed()

    async def inspect(expected):
        require(
            await body.evaluate(
                r"""(body, {expected, instructions}) => {
                    const marks = [...body.querySelectorAll('.gc-chat-command')];
                    const action = 'a,button,[role="button"],[role="link"],[onclick]';
                    if (marks.length !== expected.length ||
                        document.documentElement.scrollWidth > innerWidth + 1) return false;
                    if (instructions) {
                        const lines = body.innerText.split(/\r?\n/).filter(line => line.trim());
                        const title = body.querySelector('strong:not(.gc-chat-command)');
                        if (!title || title.innerText !== lines[0] ||
                            !lines[0].startsWith("承認待ち") || !lines[1].startsWith("案件 G-") ||
                            !lines[2].includes("原文と実行条件の両方")) return false;
                        if (!title.matches('.gc-receipt-title') ||
                            title.scrollWidth > title.clientWidth + 1 ||
                            title.firstChild?.nodeType !== Node.TEXT_NODE) return false;
                        const revision = title.innerText.match(/（第[0-9]+版）$/);
                        if (!revision) return false;
                        const version = document.createRange();
                        version.setStart(title.firstChild, revision.index);
                        version.setEnd(title.firstChild, title.innerText.length);
                        // A fallback font can split Japanese glyphs and digits into
                        // separate rectangles even when they share a line.
                        const rects = [...version.getClientRects()];
                        const line = parseFloat(getComputedStyle(title).lineHeight);
                        if (!rects.length || !Number.isFinite(line) || rects.some(r =>
                            Math.abs(r.top+r.bottom-rects[0].top-rects[0].bottom) >= line)) return false;
                        if (!expected.every((cmd,i) => lines.at(i-2) === cmd &&
                            body.innerText.split(cmd.split(' ')[0]).length === 2)) return false;
                    } else if (body.textContent !== expected[0] ||
                               body.innerText !== expected[0]) return false;
                    return marks.every((mark, i) => {
                        if (!mark.matches('strong.gc-chat-command') ||
                            mark.closest(action) || mark.querySelector(action) ||
                            mark.textContent !== expected[i] || mark.innerText !== expected[i])
                            return false;
                        const css = getComputedStyle(mark);
                        if (!css.display.startsWith('inline') || !(Number(css.fontWeight) >= 600) ||
                            css.backgroundColor === 'rgba(0, 0, 0, 0)' ||
                            mark.getClientRects().length !== 1) return false;
                        const range = document.createRange();
                        range.selectNodeContents(instructions ? mark : body);
                        const rects = [mark.getBoundingClientRect(), ...range.getClientRects()];
                        return rects.every(r => {
                            if (r.left < 0 || r.right > innerWidth ||
                                r.top < 0 || r.bottom > innerHeight) return false;
                            for (let el = body; el; el = el.parentElement) {
                                const box = el.getBoundingClientRect();
                                const style = getComputedStyle(el);
                                if (style.overflowX !== 'visible' &&
                                    (r.left < box.left - 1 || r.right > box.right + 1)) return false;
                                if (style.overflowY !== 'visible' &&
                                    (r.top < box.top - 1 || r.bottom > box.bottom + 1)) return false;
                            }
                            return true;
                        });
                    });
                }""",
                {"expected": expected, "instructions": instructions},
            )
        )

    await inspect(commands)
    if capture:
        require(re.fullmatch(r"!approve [0-9a-f]{8}", original))

        async def masked():
            await inspect([cmd.split()[0] + " XXXXXXXX" for cmd in commands])
            require(original.split()[1] not in await ui.page.locator("body").inner_text())

        await ui.capture(capture, verify_masked=masked)
    phase("390px inline command verified " + original.split()[0])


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
                text = await dm_body(mm, post)
                if text.startswith(prefix):
                    return post, text
                if "!approve " in text or re.match(
                    r"^(FAILED|CANCELLED|EXPIRED|UNKNOWN|DONE)　J-", text
                ):
                    job = ledger.latest(scope)
                    cause = failure_cause(text)
                    phase(
                        f"unexpected state={job.state} step={job.step} calls={job.calls} "
                        f"artifacts={len(ledger.artifacts(job.job_id))} cause={cause}"
                    )
                    raise ValueError("unexpected transition")
            return None

        return await until(read, 125)

    phase("CEO Japanese request without code; Research and Dev")
    dev_prompt, _ = await receive("承認待ち　Dev ")
    proposed, _ = await approval_files(mm, dev_prompt)
    require(len(proposed) <= 240 and "#" not in proposed and "\x00" not in proposed)
    try:
        allowed = ast.dump(ast.parse(proposed)) in CREW_ALLOWED
    except (SyntaxError, ValueError):
        allowed = False
    if not allowed:
        phase("Dev proposal refused before approval " + code_shape(proposed))
        raise ValueError("unexpected Dev proposal")
    dev = await checked_vote(mm, dev_prompt, proposed)
    job = ledger.latest(scope)
    require(job.state == "WAITING" and job.step == 2 and job.calls == 2)
    (work,) = (cfg.home / "cases").glob("case-*/Dev-*")
    require(
        (work / "settings.json").read_bytes() == INITIAL and not (work / "timeout.txt").exists()
    )
    phase("generated Dev program matches isolated write allowlist")
    await ui.private(root, dev_prompt["id"])
    require(re.fullmatch("[a-z0-9]{26}", topic))
    header = ui.page.locator(
        f'#threadViewerScrollContainer [id$="{topic}"] .post-message__text:visible'
    )
    hints = header.locator("strong.gc-chat-command")
    await hints.nth(1).wait_for(timeout=6000)
    require(await hints.all_text_contents() == ["!status", "!stop"])
    require(
        await hints.evaluate_all(
            """marks => marks.every(mark =>
                !mark.closest('a,button,[role=button],[role=link]') &&
                getComputedStyle(mark).backgroundColor !== 'rgba(0, 0, 0, 0)')"""
        )
    )
    phase("private case header shows status and stop")
    await ui.visible(dev_prompt, "承認待ち　Dev ")
    await ui.visible(dev_prompt, "資料を開く")
    require("作業コピーだけです。元の作業先は変わりません。" in dev_prompt["message"])
    await check_command(
        ui, dev_prompt["id"], "!approve " + dev, instructions=True, capture="command-dev-prompt"
    )
    vote_id = await ui.vote(topic, dev_prompt, dev)
    await check_command(ui, vote_id, "!approve " + dev, capture="command-dev-vote")
    prompt, _ = await receive("承認待ち　QA ")
    qa = await checked_vote(mm, prompt, QA)
    _, terms = await approval_files(mm, prompt)
    require(qa != dev and "読み取り専用" in terms)
    refs = ledger.artifacts(job.job_id)
    require(len(refs) == 2 and refs[1] in terms)
    require((work / "timeout.txt").read_bytes() == b"30")
    require(ledger.get(job.job_id).state == "WAITING")
    phase("sealed patch verified before separate QA vote")
    await ui.visible(prompt, "承認待ち　QA ")
    require("提出版のコピーを読み取るだけです。" in prompt["message"])
    await ui.visible(prompt, "資料を開く")
    await check_command(
        ui, prompt["id"], "!approve " + qa, instructions=True, capture="command-qa-prompt"
    )
    vote_id = await ui.vote(topic, prompt, qa)
    await check_command(ui, vote_id, "!approve " + qa, capture="command-qa-vote")
    outcome, result = await receive("DONE　J-" + job.job_id)
    await ui.visible(outcome, "作業が完了しました。")
    await ui.visible(outcome, "資料を開く")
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
    await ui.visible(reply, "変更と検査")
    await ui.visible(reply, "資料を開く")
    phase("touch review link visible, Drive diff +30 and independent QA verified")
    await ui.capture("review")
    # The room opens the most recent eligible DM reply. Verify the diff first,
    # then send !usage and verify that the same case now opens the usage report.
    if dest := os.getenv("GHOSTCO_SCREEN_DIR"):
        from tools.lab_office_screen import capture

        await capture(mm, channel, root, Path(dest), speakers=speakers)
    usage_id = await ui.send("!usage", topic)
    receipt, usage = await receive("モデル呼び出し")
    await ui.visible(receipt, "利用量と費用")
    require(receipt["props"].get("ghostco_drive"))
    await ui.visible(receipt, "資料を開く")
    tally = usage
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
            require(f"{caption}{sum(r[key] for r in recorded)} token" in usage)
    require(
        receipt["props"]["ghostco_root"] == root and receipt["props"]["ghostco_room"] == channel
    )
    await check_command(ui, usage_id, "!usage")
    await ui.capture("command-usage")
    await ui.visible(receipt, "利用量と費用")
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
    await ui.visible(receipt, "利用量と費用")
    phase("tapped Owner tools and returned to the same private usage report")

    # Acceptance records are independent of both execution approvals.
    await asyncio.to_thread(delivery_cli, cfg, job.job_id, refs[1], adopted=False)
    await ui.send("!adopt " + review_choice(await dm_body(mm, reply), refs[1]), topic)
    accepted, decision = await receive("採用を記録しました。")
    await ui.visible(accepted, "採用を記録しました。")
    await ui.visible(accepted, "資料を開く")
    require("未反映" in decision and refs[1] in decision)
    require("提出版 " + refs[1][:9] in accepted["message"] and "未反映" in accepted["message"])
    await ui.capture("adoption")
    await asyncio.to_thread(delivery_cli, cfg, job.job_id, refs[1], adopted=True)
    require(ledger.get(job.job_id).calls == 3)
    phase("adoption from owner DM matched QA and staged one uncommitted file in a new worktree")

    await ui.open()
    question = await ui.send("＠ミオ、＠タクミ ログインの待ち時間を確認してください。")
    refusal = await owner_reply(mm, question, "担当を確認できず")
    await ui.thread(question)
    shown = await ui.visible(refusal, "作業は開始していません")
    require("1人を指名" in shown and "＠全員" in shown)
    require(ledger.latest(Scope(mm.site, mm.owner, mm.dm, question)) is None)
    await ui.capture("assignment")
    phase("ambiguous Japanese role names produced private guidance and no job")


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
        f"PASS crew {MODEL} touch=390x844 browser_posts=7 adopted_worktree=1 wrong_role_jobs=0 owner_code=false role_bots=3 model_calls=3 https_reads=1 private_votes=2 sealed_refs=3 original_unchanged=true"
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
