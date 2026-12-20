"""LD-01..03 on a disposable lab only. Scripted source and model, real approvals and UI."""

import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from dataclasses import dataclass
from time import monotonic
from unittest.mock import patch

from playwright.async_api import async_playwright

from ghostco import cli, decisions, router
from ghostco.config import Settings
from ghostco.ledger import Ledger, Scope
from ghostco.model import Model, ModelConfig, Proposal
from tools.acceptance import require
from tools.drive_evidence import approval_files, checked_vote, record, review_choice
from tools.journey_ui import observed, walkthrough
from tools.lab_crew import QA
from tools.lab_mattermost import local_site
from tools.lab_office import until
from tools.lab_office_screen import _MEASURE, _shot, lab_chrome, lab_session
from tools.lab_speakers import FakeBrowser, ready
from tools.lab_team import fixture
from tools.lab_touch import matching_post

# Three unchanged context lines push only the guide edit onto page two.
GUIDE = ("利用案内の補足です。" * 112 + "\n") * 3 + "従来の案内\n"
WRITE = "from pathlib import Path\nPath('timeout.txt').write_bytes(b'30')\n"
EXTRA = """guide = Path('welcome.txt')
guide.write_text(guide.read_text(encoding='utf-8').replace('従来の案内', '新しい案内'), encoding='utf-8')
"""
BAD = WRITE.replace("b'30'", "b'25'")


@dataclass(frozen=True)
class Case:
    scope: Scope
    topic: str
    ticket: str
    notice: str
    done: str
    job: str
    refs: tuple[str, ...]


def run(cfg, *args):
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(cfg.workspace.parent),
        "GHOSTCO_HOME": str(cfg.home),
        "PYTHONUTF8": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }
    result = subprocess.run(
        args,
        cwd=cfg.workspace,
        env=env,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=8,
        check=False,
    )
    require(result.returncode == 0)
    return result.stdout.decode().rstrip()


def baseline(cfg):
    repo = cfg.workspace
    require(not run(cfg, "git", "status", "--porcelain"))
    return (
        run(cfg, "git", "branch", "--show-current"),
        run(cfg, "git", "rev-parse", "HEAD"),
        run(cfg, "git", "ls-files", "--stage"),
        {f.name: f.read_bytes() for f in repo.iterdir() if f.name != ".git"},
    )


def deliver(cfg, case, original):
    target = cfg.workspace.parent / "adopted"
    require(baseline(cfg) == original and not os.path.lexists(target))
    trees = run(cfg, "git", "worktree", "list", "--porcelain")
    branches = set(run(cfg, "git", "branch", "--format=%(refname:short)").splitlines())
    args = (
        "ghostco",
        "prepare-delivery",
        "J-" + case.job,
        case.refs[-2],
        "--workspace",
        str(cfg.workspace),
    )
    summary = f"提出版 {case.refs[-2]}　HEAD {original[1]}　追加・更新 1件　削除 0件"
    preview = run(cfg, *args)
    require(summary in preview and "未適用" in preview and not os.path.lexists(target))
    require(run(cfg, "git", "worktree", "list", "--porcelain") == trees)
    applied = run(cfg, *args, "--destination", str(target))
    require(summary in applied and "未コミット" in applied)
    git = ("git", "-C", str(target))
    branch = run(cfg, *git, "branch", "--show-current")
    require(branch.startswith("ghostco/") and branch not in branches)
    after = run(cfg, "git", "worktree", "list", "--porcelain")
    require(
        after.startswith(trees)
        and f"worktree {target}\n" in after
        and after.count("worktree ") == 2
    )
    require(run(cfg, *git, "rev-parse", "HEAD") == original[1])
    require(run(cfg, *git, "ls-files", "--stage") == original[2])
    require(run(cfg, *git, "status", "--short") == " M timeout.txt")
    require((target / "timeout.txt").read_bytes() == b"30" and baseline(cfg) == original)


async def prepare(mm, ledger, channel, label, edits, proposals):
    for code in edits:
        proposals.extend(
            (Proposal("待機時間を変更します。", code), Proposal("待機時間を更新しました。"))
        )
    root = (
        await mm.post(
            f"@all {label}の待ち時間を timeout.txt で30秒に変更し、検査してください。",
            channel=channel,
        )
    )["id"]
    scope = Scope(mm.site, mm.owner, channel, root)
    seen = set()
    topic = None

    async def receive(prefix):
        async def read():
            for p in reversed(await mm.posts()):
                if (
                    p["user_id"] != mm.bot
                    or p["id"] in seen
                    or p["props"].get("ghostco_root") != root
                ):
                    continue
                seen.add(p["id"])
                require(p["channel_id"] == mm.dm and p["props"]["ghostco_room"] == channel)
                kind = p["props"].get("ghostco_kind")
                body = await record(mm, p) if kind == "result" else p["message"]
                if body.removeprefix("```\n").startswith(prefix):
                    return p
                require(
                    "!approve " not in p["message"]
                    and not re.search(
                        r"^(?:FAILED|UNKNOWN|EXPIRED|CANCELLED|DONE)　J-",
                        body,
                        re.MULTILINE,
                    )
                )
            return None

        return await until(read, 25)

    for edit in edits:
        for role, code in (("Dev", edit), ("QA", QA)):
            p = await receive("承認待ち　" + role + " ")
            topic = topic or p["root_id"]
            require(topic and topic == p["root_id"] and ledger.latest(scope).state == "WAITING")
            vote = await checked_vote(mm, p, code)
            require(re.fullmatch(r"[0-9a-f]{8}", vote))
            if role == "QA":
                _, terms = await approval_files(mm, p)
                require("読み取り専用" in terms)
                require(ledger.artifacts(ledger.latest(scope).job_id)[-1] in terms)
            await mm.post("!approve " + vote, topic)
    job = ledger.latest(scope).job_id
    result = await receive("DONE　J-" + job)
    require(result["props"]["ghostco_kind"] == "result" and result["props"]["ghostco_drive"])
    report = await record(mm, result)
    refs = ledger.artifacts(job)
    require(not proposals and len(refs) == 1 + 2 * len(edits))
    require(result["root_id"] == topic and all(ref in report for ref in refs))
    require(report.count("TIMEOUT　FAILED") == len(edits) - 1)
    require("TIMEOUT　DONE" in report and ledger.get(job).state == "DONE")
    require(not decisions.decision(ledger, scope))

    async def finished():
        return next(
            (
                p
                for p in await mm.posts(channel)
                if p["user_id"] == mm.bot and p["root_id"] == root and "**完了**" in p["message"]
            ),
            None,
        )

    notice = await until(finished, 10)
    require(notice["props"]["ghostco_owner"] == mm.owner and "未反映" in notice["message"])
    ticket = re.search(r"G-[A-F0-9]{4}-[A-F0-9]{4}", notice["message"])[0]
    parent = await mm.api("/posts/" + topic)
    require(
        parent["channel_id"] == mm.dm
        and parent["user_id"] == mm.bot
        and not parent["root_id"]
        and ticket in parent["message"]
    )
    return Case(scope, topic, ticket, notice["id"], result["id"], job, refs)


async def evidence(page, mm, output, name):
    # Votes and previews can be outside the Markdown message wrapper.
    approval_text = re.compile(r"!(?:approve|reject)\s+[a-f0-9]{8}", re.IGNORECASE)
    posts = page.locator("pre, .post-message__text, .post-message, .post")
    matches = posts.filter(has_text=approval_text).or_(page.get_by_text(approval_text))
    await matches.evaluate_all("""nodes => {
        for (const node of nodes) {
            const target = node.closest('.post') || node;
            if (target === document.body || target === document.documentElement ||
                target.querySelector('#threadViewerScrollContainer, #postListScrollContainer'))
                continue;
            for (const el of [target, ...target.querySelectorAll('*')])
                el.style.setProperty('visibility', 'hidden', 'important');
        }
    }""")
    if approval_text.search(await page.locator("body").inner_text()):
        print("FAIL LD evidence approval text still visible", flush=True)
        require(False)
    await _shot(page, mm, output / f"ld-{name}.png")


async def rendered(page, pid, word):
    node = page.locator(f'#threadViewerScrollContainer [id$="{pid}"]').filter(has_text=word).last
    await node.wait_for()
    expand = node.get_by_text("さらに表示", exact=True).last
    if await expand.is_visible():
        await expand.click()
        await expand.wait_for(state="hidden")
    await node.scroll_into_view_if_needed()
    require(word in await node.inner_text())
    return node


async def open_case(mm, browser, case, label, output, latest=None):
    context = await browser.new_context(
        viewport={"width": 1440, "height": 900}, locale="ja-JP", service_workers="block"
    )
    await lab_session(mm, context)
    page = await context.new_page()
    page.set_default_timeout(10000)
    await page.goto(
        mm.site + "/labteam/channels/lab-office", wait_until="domcontentloaded", timeout=18000
    )
    editor = page.locator("#create_post #post_textbox:visible")
    chooser = page.get_by_text(
        re.compile(
            r"^(ブラウザで閲覧する|view in browser|use browser|open in browser)$", re.IGNORECASE
        )
    ).first
    await editor.or_(chooser).first.wait_for(timeout=15000)
    if await chooser.is_visible():
        await chooser.click()
    await editor.wait_for()
    modal = page.locator('[role="dialog"]:visible, .modal:visible').first
    dismiss = modal.get_by_role(
        "button", name=re.compile(r"^(スキップ|閉じる|後で|了解しました|わかりました|あとで|了解)$")
    ).first
    for _ in range(3):
        if not await dismiss.is_visible():
            break
        await dismiss.click()
    require(
        await page.evaluate("[innerWidth, innerHeight, navigator.maxTouchPoints]") == [1440, 900, 0]
    )
    start = monotonic()
    card = page.locator(f'[id$="{case.scope.root}"]').filter(has_text=label).first
    await card.wait_for()
    latest_ok = True
    if latest:
        await observed(page, mm, output, "lead-start")
        await walkthrough(page)
        await page.locator("#global-header .gc-home").click()
        dialog = page.locator("#gc-workspace[open]")
        await dialog.locator('[data-go="desk"]').click()
        await dialog.get_by_text("本人用ツール", exact=True).first.wait_for()
        button = dialog.locator('[data-private="case"]')
        await dialog.locator('.gc-body[aria-busy="true"]').wait_for(state="hidden", timeout=8000)
        latest_ok = await button.is_visible() and latest.ticket in await button.inner_text()
        await evidence(page, mm, output, "01-desk")
        await dialog.locator(".gc-dismiss").click()
        await dialog.wait_for(state="hidden")
        if not latest_ok:
            print("FAIL LD-01 latest ticket absent or incorrect on fresh room", flush=True)
    await (
        card.locator('button:visible, [class*="reply-count"]:visible, [id*="replyCount"]:visible')
        .filter(has_text=re.compile("返信|repl(?:y|ies)", re.IGNORECASE))
        .first.click()
    )
    notice = await rendered(page, case.notice, case.ticket)
    require("完了" in await notice.inner_text())
    entry = page.locator(
        f'#threadViewerScrollContainer [id$="{case.notice}"] .gc-private-open:visible'
    ).last
    await entry.wait_for()
    for caption in ("了解", "いいえ、自分で調べます"):
        button = page.get_by_text(caption, exact=True).first
        if await button.is_visible():
            await button.click()
    await entry.scroll_into_view_if_needed()
    if latest:
        await evidence(page, mm, output, "01-room")
    async with page.expect_request(f"{mm.site}/labteam/pl/{case.done}"):
        await entry.click()
    await page.locator("#reply_textbox:visible").wait_for(timeout=15000)
    result = await mm.api("/posts/" + case.done)
    require(result["root_id"] == case.topic)
    await open_record(page, result, await record(mm, result))
    await close_record(page)
    await rendered(page, case.topic, case.ticket)
    return page, start, latest_ok


async def open_record(page, post, body):
    refs = post["props"].get("ghostco_drive")
    if not refs:
        return await rendered(page, post["id"], body.splitlines()[0])
    fid = json.loads(refs)[0]["id"]
    require(re.fullmatch("[0-9a-f]{32}", fid))
    button = page.locator(
        f'#threadViewerScrollContainer [id$="{post["id"]}"] button[data-gc-file="{fid}"]'
    ).filter(has_text="資料を開く")
    await button.click()
    preview = page.locator('section.gc-library [data-drive="preview"]:visible')
    await preview.wait_for()
    require(await preview.text_content() == body)
    return preview


async def close_record(page):
    drive = page.locator("section.gc-library:visible")
    if await drive.count():
        await page.keyboard.press("Escape")
        await drive.wait_for(state="hidden")


async def command(mm, page, case, text, expected, *, copy_from=None):
    if copy_from is None:
        await close_record(page)
    editor = page.locator("#reply_textbox:visible")
    require(not await editor.input_value())
    seen = {p["id"] for p in await mm.posts()}
    if copy_from is not None:
        # Select precisely the command shown in the final review, then use Chrome's clipboard.
        selected = await copy_from.evaluate("""node => {
            const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
            for (let i=0; i<1500; ++i) {
                const n = walker.nextNode();
                if (!n) break;
                const m = /^採用　(!adopt R-[0-9A-F]{4}-[0-9A-F]{4})$/m.exec(n.data);
                if (!m) continue;
                const range = new Range();
                range.setStart(n,m.index+m[0].length-m[1].length); range.setEnd(n,m.index+m[0].length);
                const s = getSelection(); s.removeAllRanges(); s.addRange(range);
                return s.toString();
            }
        }""")
        require(selected == text)
        await page.keyboard.press("Control+c")
        await close_record(page)
        await editor.click()
        await page.keyboard.press("Control+v")
    else:
        await editor.click()
        await editor.fill(text)
    require(await editor.input_value() == text)
    await editor.press("Enter")

    async def received():
        posts = await mm.posts()
        sent = matching_post(posts, seen, mm.owner, mm.dm, case.topic, text)
        if not sent:
            return None
        return next(
            (
                p
                for p in posts
                if p["id"] not in seen and p["user_id"] == mm.bot and p["root_id"] == case.topic
            ),
            None,
        )

    reply = await until(received, 12)
    require(
        reply["props"]["ghostco_root"] == case.scope.root
        and reply["props"]["ghostco_room"] == case.scope.channel
    )
    kind = {"!review": "review", "!status": "status"}.get(text.split()[0], "decision")
    require(reply["channel_id"] == mm.dm)
    body = await record(mm, reply)
    if expected in ("最新の提出版を指定してください", "記録済みの判断は変更できません"):
        # A rejection creates no decision file. The user must be able to try again from this reply.
        require(
            kind == "decision"
            and not reply["props"].get("ghostco_kind")
            and "ghostco_drive" not in reply["props"]
        )
        require(body == reply["message"] and body.startswith(expected) and "!review" in body)
        return await open_record(page, reply, body)
    require(reply["props"].get("ghostco_kind") == kind)
    require(expected in body and not reply["edit_at"] and not reply["delete_at"])
    if kind in ("review", "decision"):
        caption = reply["message"]
        require(
            case.ticket in caption
            and "提出版 " + case.refs[-2][:9] in caption
            and "未反映" in caption
        )
        body_node = page.locator(
            f'#threadViewerScrollContainer [id$="{reply["id"]}"].post-message__text:visible'
        )
        title = body_node.locator("strong:not(.gc-chat-command)").first
        await title.wait_for()
        require(await title.inner_text() == caption.partition("\n")[0])
    if kind == "review":
        require(reply["message"].startswith(expected) and reply["props"]["ghostco_drive"])
    if kind == "status" or expected == "採用を記録":
        require(reply["props"]["ghostco_drive"])
    return await open_record(page, reply, body)


async def status(mm, page, case, choice="未記録"):
    node = await command(mm, page, case, "!status", "J-" + case.job)
    text = await node.inner_text()
    require("J-" + case.job + " DONE" in text and "判断　" + choice in text)
    require(all(ref in text for ref in case.refs))
    return node


async def inspect_diff(mm, page, case, output):
    first = await command(mm, page, case, "!review", "変更と検査　1/2")
    text = await first.inner_text()
    require(
        all(
            s in text
            for s in ("変更ファイル 2件", "timeout.txt", "welcome.txt", "-20", "+30", "!review 2")
        )
    )
    require(not any(s in text for s in ("新しい案内", "!adopt ", "省略")))
    require((await first.evaluate(_MEASURE, "+30"))[0])
    await evidence(page, mm, output, "02-first")
    last = await command(mm, page, case, "!review 2", "変更と検査　2/2")
    text = await last.inner_text()
    require(
        all(
            s in text
            for s in (
                "-従来の案内",
                "+新しい案内",
                "QA 合格 " + case.refs[-1],
                "!adopt " + review_choice(text, case.refs[-2]),
            )
        )
    )
    require("省略" not in text and case.refs[1] not in text)
    require((await last.evaluate(_MEASURE, "+新しい案内"))[0])
    await evidence(page, mm, output, "02-last")


async def journey(mm, browser, cfg, channel, proposals, output):
    ledger = Ledger(cfg.ledger)
    original = await asyncio.to_thread(baseline, cfg)

    async def setup(label, *edits):
        return await prepare(mm, ledger, channel, label, edits, proposals)

    a = await setup("ログイン", WRITE)
    b = await setup("アップロード", WRITE)
    require(a.ticket != b.ticket and a.topic != b.topic)
    page, start, latest_ok = await open_case(mm, browser, a, "ログイン", output, b)
    await status(mm, page, a)
    require(not decisions.decision(ledger, b.scope))
    print(
        f"LD-01 seconds={monotonic() - start:.2f} latest_match={int(latest_ok)} identified=3/3",
        flush=True,
    )
    await page.context.close()

    review = await setup("ログイン（案内文の確認用）", BAD, WRITE + EXTRA)
    page, start, _ = await open_case(mm, browser, review, "ログイン", output)
    await status(mm, page, review)
    await inspect_diff(mm, page, review, output)
    require(not decisions.decision(ledger, review.scope))
    print(
        f"LD-02 seconds={monotonic() - start:.2f} pages=2 files=2 QA=timeout_bytes_only", flush=True
    )
    # Separate undecided data for the two intentional negative trials.
    for wrong in (b.refs[-2], review.refs[1]):
        await command(mm, page, review, "!adopt " + wrong, "最新の提出版を指定してください")
        await status(mm, page, review)
        require(not decisions.decision(ledger, review.scope))
    await evidence(page, mm, output, "03-rejected")
    await page.context.close()

    final = await setup("ログイン（採用候補）", BAD, WRITE)
    other = await setup("アップロード（別件）", WRITE)
    page, start, _ = await open_case(mm, browser, final, "ログイン", output)
    await status(mm, page, final)
    last = await command(mm, page, final, "!review", "変更と検査　1/1")
    text = await last.inner_text()
    revision = final.refs[-2]
    require(
        all(
            s in text
            for s in (
                "変更ファイル 1件",
                "timeout.txt",
                "-20",
                "+30",
                "QA 合格 " + final.refs[-1],
                "!adopt " + review_choice(text, revision),
            )
        )
    )
    require(all(s not in text for s in (other.refs[-2], final.refs[1], "省略", "welcome.txt")))
    require((await last.evaluate(_MEASURE, "!adopt"))[0])
    await evidence(page, mm, output, "03-review")
    adopt = "!adopt " + review_choice(text, revision)
    accepted = await command(mm, page, final, adopt, "採用を記録", copy_from=last)
    text = await accepted.inner_text()
    require("未反映" in text and revision in text)
    await evidence(page, mm, output, "03-adopted")
    await status(mm, page, final, "採用")
    await command(mm, page, final, adopt, "採用を記録")
    await command(mm, page, final, "!decline " + revision, "記録済みの判断は変更できません")
    await status(mm, page, final, "採用")
    await page.context.close()
    with closing(sqlite3.connect(cfg.ledger.as_uri() + "?mode=ro", uri=True)) as db:
        require(
            db.execute("SELECT job_id, patch_ref, qa_ref, choice FROM patch_decisions").fetchall()
            == [(final.job, revision, final.refs[-1], "adopt")]
        )
    for case in (a, b, review, final, other):
        require(ledger.latest(case.scope).job_id == case.job)
        require(decisions.decision(ledger, case.scope) == ("adopt" if case == final else ""))
        thread = await mm.api(f"/posts/{case.scope.root}/thread")
        for p in thread["posts"].values():
            if p["id"] == case.scope.root:
                continue
            require(p["user_id"] != mm.owner)
            require(
                not any(
                    key in p["message"] + json.dumps(p["props"])
                    for key in (
                        mm.dm,
                        case.topic,
                        case.job,
                        *case.refs,
                        "ghostco_drive",
                        "!reject",
                        "!approve",
                        "!adopt",
                        "http",
                    )
                )
            )
    print(f"LD-03 seconds={monotonic() - start:.2f} rejected=2 rechecked=2 adopted=1", flush=True)
    await asyncio.to_thread(deliver, cfg, final, original)
    if not latest_ok:
        raise ValueError("LD-01 latest ticket not matched on the initial room screen")


async def exercise(mm, folder, room, speakers, output):
    """Parent supplies the third provision() result via patch.dict(os.environ, tokens)."""
    async with asyncio.timeout(210):
        require(sys.platform == "linux" and os.geteuid() != 0)
        require(
            local_site(mm.site.removeprefix("http://"))
            == mm.site
            == str(mm.client.base_url).rstrip("/")
        )
        require(not any(folder.iterdir()) and output.is_dir())
        repo, roster, _ = fixture(folder)
        home = folder / "state"
        home.mkdir(mode=0o700)
        ModelConfig("http://127.0.0.1:1", "scripted-lead").save(home)
        checks = folder / "checks.json"
        checks.write_text(json.dumps({"TIMEOUT": QA}), encoding="utf-8")
        office = folder / "rooms.json"
        office.write_text(json.dumps({"rooms": [room], "speakers": speakers}), encoding="utf-8")
        proposals = []
        source = FakeBrowser(home)

        async def propose(self, instructions, messages, **options):
            return proposals.pop(0)

        env = dict(mm.cli_env(), GHOSTCO_HOME=str(home), GHOSTCO_WORKSPACE=str(repo))
        with (
            patch.dict(os.environ, env),
            patch.object(Model, "propose", propose),
            patch.object(router, "Browser", return_value=source),
        ):
            cfg = Settings.environment()
            with cli.transport_tokens() as credentials:
                require(all(credentials.get(role) for role in speakers))
                (repo / "timeout.txt").write_bytes(b"20")
                (repo / "welcome.txt").write_text(GUIDE, encoding="utf-8")
                run(cfg, "git", "add", "timeout.txt", "welcome.txt")
                run(
                    cfg,
                    "git",
                    "-c",
                    "user.name=Lab",
                    "-c",
                    "user.email=lab@example.invalid",
                    "-c",
                    "commit.gpgsign=false",
                    "commit",
                    "-qm",
                    "Initial wait and guide",
                )
                task = asyncio.create_task(
                    cli.serve(cfg, (roster, checks), office_path=office, speaker_tokens=credentials)
                )
                try:
                    await ready(mm, task)
                    async with async_playwright() as pw:
                        browser = await lab_chrome(pw)
                        try:
                            try:
                                await journey(
                                    mm, browser, cfg, room["channel_id"], proposals, output
                                )
                            except Exception:
                                if browser.contexts and browser.contexts[-1].pages:
                                    await observed(
                                        browser.contexts[-1].pages[-1], mm, output, "lead-blocked"
                                    )
                                raise
                        finally:
                            await browser.close()
                    require(not task.done() and not proposals and len(source.questions) == 5)
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
