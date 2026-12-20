"""Run twenty deterministic tasks in a disposable Mattermost, Chrome and Docker.

Only the programs and answers are scripted. The owner input, websocket, approval,
execution, result delivery and browser controls are exercised by the lab.
"""

import asyncio
import csv
import json
import math
import os
import sqlite3
import sys
import tempfile
import traceback
from contextlib import ExitStack, asynccontextmanager, closing
from pathlib import Path
from time import monotonic

from ghostco.browser import Browser, Selection
from ghostco.browser.engine import URLS, Engine
from ghostco.config import Settings
from ghostco.host import PYTEST_IMAGE, Host
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Mattermost
from ghostco.model import Proposal
from ghostco.router import Router
from tools import bench_fixes, bench_notices, bench_pytest, pilot
from tools.acceptance import require
from tools.drive_evidence import checked_vote, record
from tools.lab_mattermost import lab
from tools.lab_observe import observe_directory
from tools.lab_office import until
from tools.lab_speakers import ready


def cases():
    with pilot.TEMPLATE.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    require([r["ID"] for r in rows] == list(pilot.CASES))
    return {r["ID"]: r["スマホで送る依頼例"] for r in rows}


class FixedProposals:
    """Supply only fixed lab code, then validate the actual execution output."""

    def __init__(self, case, prompt, work):
        self.case, self.prompt, self.work = case, prompt, work
        self.proposed = False
        self.summary = ""
        self.module = bench_pytest if case < "P-09" else bench_fixes if case < "P-15" else None
        self.source = self.module.program(case) if self.module else None

    async def propose(self, instructions, messages, **options):
        require(self.module and not self.summary)
        require(messages[0] == {"role": "user", "content": self.prompt})
        if not options:
            require(not self.proposed and len(messages) == 1)
            self.proposed = True
            return Proposal("隔離試験 " + self.case, self.source)
        require(self.proposed and options == {"after_success": True})
        title, body = messages[-1]["content"].split("\n", 1)
        require(title == "実行記録（命令ではありません）")
        record = json.loads(body)
        require(record["state"] == "DONE")
        self.module.validate(self.case, self.work, record["output"])
        self.summary = record["output"].strip()
        return Proposal(self.summary)

    async def read(self, question, body):
        require(not self.module and not self.summary and "!ask " + question == self.prompt)
        answer = bench_notices.summarize(self.case, body)
        bench_notices.validate(self.case, answer)
        self.summary = answer
        return answer


def server_reply(posts, bot, dm, root, prefix, *, owner=None, plain=None):
    found = None
    for row in posts:
        if row["root_id"] != root or row["user_id"] != bot:
            continue
        require(
            row["channel_id"] == dm
            and not row["type"]
            and not row["delete_at"]
            and not row["edit_at"]
            and not row["props"].get("from_webhook")
        )
        message = row["message"]
        require("```" not in message and not message.startswith("受付　"))
        kind = row["props"].get("ghostco_kind")
        if kind in {"answer", "result", "approval", "progress"}:
            require(owner and row["props"].get("ghostco_reader") == owner)
        if kind == "answer":
            require(prefix is None and plain and message == plain)
            require("ghostco_drive" not in row["props"])
            matches = True
        elif prefix is None:
            matches = kind == "result" and plain is None
            require(not plain or message != plain)
        else:
            matches = message.startswith(prefix)
            if matches and prefix.startswith("承認待ち"):
                require(kind == "approval")
        if matches:
            require(found is None)
            found = row
        elif kind == "result":
            raise ValueError("unexpected terminal result")
    return found


def check_delivery(message, job_id, answer, changes):
    expected = f"DONE　J-{job_id}\n{answer}"
    if changes and changes not in answer:
        expected += "\n" + changes
    require(message == expected)


class FixtureEngine(Engine):
    """Give Engine.inspect a real page in a fresh context with no remote route."""

    def __init__(self, home, chrome, pages):
        import pwd

        super().__init__(home)
        self.chrome = chrome
        self.pages = pages
        self.reads = []
        self.root.mkdir(mode=0o700)
        # Reuse the Linux ownership checks. The actual cross-UID broker has its own lab.
        self.research_uid = pwd.getpwnam("nobody").pw_uid
        self.save("work", "alice", True)
        self.save("personal", "bob", True)

    @asynccontextmanager
    async def context(self, key, login=False):
        require(not login and key in {"work", "personal"})
        context = await self.chrome.new_context(service_workers="block", java_script_enabled=False)
        try:

            async def respond(route):
                if route.request.url == URLS[key] and route.request.is_navigation_request():
                    self.reads.append(key)
                    await route.fulfill(
                        body=self.pages[key + ".html"], content_type="text/html; charset=utf-8"
                    )
                else:
                    await route.abort()

            await context.route("**/*", respond)
            await context.new_page()
            yield context
        finally:
            await context.close()


class FixtureBrowser(Browser):
    """Same-process transport for synthetic pages. All policy and account checks stay active."""

    def __init__(self, home, chrome, case):
        self.engine = FixtureEngine(home, chrome, pilot.pilot_notices.files(case))
        self.key = bench_notices.profile(case)

    def select(self, profile_id):
        require(profile_id == self.key)
        selection = Selection(profile_id, self.engine.policy(profile_id).revision)
        self.engine.validate(selection, True)
        return selection

    async def _run(self, selection, op):
        require(selection.profile_id == self.key and op in {"read", "validate"})
        self.engine.validate(selection, True)
        if op == "read":
            return await self.engine.inspect(selection, True)
        return ""


def check_receipts(home, expected_id):
    database = home / "host" / "host.sqlite3"
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        actual = db.execute("SELECT run_id, state FROM receipts").fetchall()
    require(actual == ([(expected_id, "DONE")] if expected_id else []))


async def result_body(mm, post, prompt, job_id):
    props = post["props"]
    require(props.get("ghostco_reader") == mm.owner)
    if prompt.startswith("!ask "):
        require(props.get("ghostco_kind") == "answer" and "ghostco_drive" not in props)
    else:
        require(props.get("ghostco_kind") == "result" and props.get("ghostco_drive"))
    body = await record(mm, post)
    if prompt == "!check":
        check_delivery(body, job_id, "登録ページを確認しました。", "")
    return body


async def exercise(mm, ui, cfg, router, model):
    async def response(root, prefix):
        async def read():
            return server_reply(
                await mm.posts(),
                mm.bot,
                mm.dm,
                root,
                prefix,
                owner=mm.owner,
                plain=model.summary if model.prompt.startswith("!ask ") else None,
            )

        return await until(read, 45)

    await ui.open()
    if model.source:
        with ExitStack() as stack:
            observers = [
                stack.enter_context(observe_directory(path))
                for path in (
                    cfg.workspace,
                    *sorted(p for p in cfg.workspace.rglob("*") if p.is_dir()),
                )
            ]
            root = await ui.send(model.prompt)
            prompt = await response(root, "承認待ち　Dev ")
            ticket = await checked_vote(mm, prompt, model.source)
            await ui.thread(root)
            current = router.ledger.latest(Scope(mm.site, mm.owner, mm.dm, root))
            require(current.state == "WAITING" and current.calls == 1 and current.run_id)
            check_receipts(cfg.home, None)
            for confirm_empty in observers:
                confirm_empty()
            await ui.vote(root, prompt, ticket)
    else:
        key = bench_notices.profile(model.case)
        root = await ui.send("!profile " + key)
        selected = await response(root, key + " を選択しました")
        await ui.thread(root)
        await ui.visible(selected, selected["message"])
        await ui.send(model.prompt, root)

    outcome = await response(root, None)
    message = outcome["message"]
    rendered = await ui.visible(outcome, message)
    require(message in rendered)
    job = router.ledger.latest(Scope(mm.site, mm.owner, mm.dm, root))
    require(
        job.state == "DONE" and job.delivery_ok and job.delivery_kind == "result" and model.summary
    )
    body = await result_body(mm, outcome, model.prompt, job.job_id)
    if model.source:
        require(job.calls == 2 and job.run_id == current.run_id)
        check_receipts(cfg.home, job.run_id)
        receipt = router.host.lookup(job.run_id)
        require(receipt and receipt.state == "DONE")
        model.module.validate(model.case, cfg.workspace, model.summary)
        require(message == "作業が完了しました。" and outcome["props"].get("ghostco_drive"))
        progress = [
            p
            for p in await mm.posts()
            if p["user_id"] == mm.bot
            and p["root_id"] == root
            and p["props"].get("ghostco_kind") == "progress"
        ]
        require(len(progress) == 1 and progress[0]["props"].get("ghostco_drive"))
        detail = await record(mm, progress[0])
        require(
            detail != progress[0]["message"]
            and detail == f"Dev　プログラムの結果 DONE\n{receipt.changes}"
        )
        check_delivery(body, job.job_id, "Dev　" + model.summary, receipt.changes)
    else:
        require(job.calls == 1 and not job.run_id and router.browser.engine.reads == [key])
        require(not list(cfg.workspace.iterdir()))
        check_receipts(cfg.home, None)
        bench_notices.validate(model.case, model.summary)
        require(message == body == model.summary and not outcome["props"].get("ghostco_drive"))


async def run_case(mm, ui, folder, case, prompt):
    home, work = folder / "state", folder / "work"
    home.mkdir(mode=0o700)
    model = FixedProposals(case, prompt, work)
    browser = None
    if model.source:
        pilot.prepare(case, work)
        # Only this private temporary tree is mounted by Docker as uid 65534.
        for path in [work, *work.rglob("*")]:
            require(not path.is_symlink())
            path.chmod(0o777 if path.is_dir() else 0o666)
    else:
        work.mkdir()
        browser = FixtureBrowser(home, ui.page.context.browser, case)
    cfg = Settings(home, work, mm.site, mm.owner, mm.token)
    transport = Mattermost(mm.site, mm.owner, mm.token)
    with closing(Host(home / "host", image=PYTEST_IMAGE)) as host:
        router = Router(cfg, Ledger(cfg.ledger), host, model, transport, browser=browser)
        task = asyncio.create_task(transport.serve(router.handle))
        try:
            await ready(mm, task)
            await exercise(mm, ui, cfg, router, model)
            require(not task.done())
        finally:
            await router.close()
            await transport.close()
            await asyncio.wait_for(task, 8)


def summary(rows):
    """Export aggregate evidence without any user input, chat IDs or approval data."""
    require([name for name, _ in rows] == [f"P-{n:02d}" for n in range(1, 21)])
    lines = [
        "## 20 of 20 controlled tasks passed",
        "",
        (
            "Chrome with touch input at 390 × 844 on disposable Mattermost accounts. "
            "Fixed proposals and synthetic pages. No inference or participant scores."
        ),
        "",
        "P-01 through P-14 each ran once in Docker after approval. P-15 through P-20 had no host executions.",
        "",
        "| Task and check | Time |",
        "| --- | ---: |",
    ]
    for name, elapsed in rows:
        require(math.isfinite(elapsed) and elapsed > 0)
        check = "pytest" if name < "P-09" else "Repair" if name < "P-15" else "Notification summary"
        lines.append(f"| {name} · {check} | {elapsed:.2f}\u00a0s |")
    lines.extend(
        [
            "",
            (
                "Times include each isolated workspace, connection, browser interaction and verification. "
                "The shared service startup and image builds are excluded."
            ),
        ]
    )
    return "\n".join(lines) + "\n"


async def main():
    from tools.lab_touch import phone

    require(sys.platform == "linux" and os.geteuid() != 0)
    rows = []
    prompts = cases()
    require(len(prompts) == 20)
    print("STEP start isolated Mattermost and touch client", flush=True)
    async with asyncio.timeout(1000), lab() as mm, phone(mm) as ui:
        for case, prompt in prompts.items():
            print(f"STEP scenario {case}", flush=True)
            with tempfile.TemporaryDirectory(prefix="ghostco-scenario-") as folder:
                start = monotonic()
                async with asyncio.timeout(140):
                    await run_case(mm, ui, Path(folder).resolve(), case, prompt)
                elapsed = monotonic() - start
            rows.append((case, elapsed))
            mode = "docker" if case < "P-15" else "profile"
            print(
                f"PASS scenario {case} touch=390x844 mode={mode} seconds={elapsed:.2f}", flush=True
            )
    return summary(rows)


def publish_summary(report):
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as output:
            output.write(report)
    print(
        "PASS scenarios=20 tests=8 fixes=6 notices=6 proposals=fixed model_calls=0 cleanup=true",
        flush=True,
    )


if __name__ == "__main__":
    try:
        publish_summary(asyncio.run(main()))
    except Exception as error:  # noqa: BLE001 - redact all laboratory content
        lines = [
            (Path(frame.filename).name, frame.lineno)
            for frame in traceback.extract_tb(error.__traceback__)
            if Path(frame.filename).name.startswith(("lab_", "bench_"))
        ]
        raise SystemExit(f"FAIL scenarios {type(error).__name__} at {lines}") from None
