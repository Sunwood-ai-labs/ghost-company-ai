"""An owner DM, a managed HTTPS report, real inference, and separate Dev / QA votes."""

import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager, closing
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import BrowserType

from ghostco.browser.engine import URLS, Engine
from ghostco.config import Settings, instance_lock
from ghostco.host import IMAGE, Host
from ghostco.ledger import Ledger, Scope
from ghostco.model import Model, ModelConfig
from ghostco.review import review
from ghostco.router import Router
from tools.acceptance import require
from tools.drive_evidence import approval_files, checked_vote, record
from tools.lab_browser import certificate
from tools.lab_inference import MODEL, completions, ollama, phase
from tools.lab_mattermost import ObservedTransport, docker, lab

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEV = """from pathlib import Path
Path("settings.json").write_text('{"login_timeout_seconds":30}', encoding="utf-8")"""
INITIAL = b'{"login_timeout_seconds":1}'
QUESTION = "登録資料の待機時間の問題を確認し、次の修正と必須検査をお願いします。"


async def dm_body(mm, post):
    """Read a report from Drive without modifying its Mattermost post."""
    message = post["message"]
    require("```" not in message)
    kind = post["props"].get("ghostco_kind")
    if kind == "approval":
        require(message.startswith(("承認待ち　Dev ", "承認待ち　QA ")))
        return message
    require("!approve " not in message and not message.startswith("承認待ち　"))
    body = await record(mm, post)
    if kind in ("result", "review", "status", "progress") or body.startswith("DONE　J-"):
        require(post["props"].get("ghostco_drive"))
    if body.startswith("DONE　J-"):
        require(kind == "result" and message.startswith("作業が完了しました。"))
    return body


@asynccontextmanager
async def document(folder):
    tls, pin = certificate(folder)
    visits = []
    app = web.Application()

    async def report(request):
        visits.append(request.path)
        return web.Response(
            content_type="text/html",
            text="<body>ログイン再現試験。待機1秒では失敗。待機30秒では成功した。</body>",
        )

    app.router.add_get("/observations", report)
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=3)
    await runner.setup()
    launch = BrowserType.launch_persistent_context

    async def restricted(self, folder, **kwargs):
        require(not folder and kwargs.get("chromium_sandbox"))
        return await launch(
            self,
            folder,
            **kwargs,
            args=[
                f"--ignore-certificate-errors-spki-list={pin}",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                "--proxy-server=http://127.0.0.1:1",
                "--proxy-bypass-list=127.0.0.1",
                "--disable-background-networking",
                "--disable-quic",
            ],
        )

    try:
        await web.TCPSite(runner, "127.0.0.1", 0, ssl_context=tls).start()
        origin = f"https://127.0.0.1:{runner.addresses[0][1]}/observations"
        with (
            patch.dict(URLS, public=origin),
            patch.object(BrowserType, "launch_persistent_context", restricted),
        ):
            yield visits
    finally:
        await runner.cleanup()


def fixture(folder):
    repo = folder / "repo"
    repo.mkdir()
    (repo / "settings.json").write_bytes(INITIAL)
    for args in (["init", "-q"], ["add", "settings.json"], ["commit", "-qm", "Initial test value"]):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Lab",
                "-c",
                "user.email=lab@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=repo,
            capture_output=True,
            timeout=7,
            check=True,
        )
    roster = json.loads((EXAMPLES / "roster.example.json").read_bytes())
    roster["employees"][0]["profile_id"] = "public"
    path = folder / "roster.json"
    path.write_text(json.dumps(roster), encoding="utf-8")
    return repo, path, EXAMPLES / "checks.example.json"


async def owner_reply(mm, root, expected):
    """Observe one fresh private refusal without exposing the original request."""
    async with asyncio.timeout(14):
        for _ in range(50):
            replies = [
                post
                for post in await mm.posts()
                if post["root_id"] == root and post["user_id"] == mm.bot
            ]
            if replies:
                require(len(replies) == 1)
                post = replies[0]
                require(
                    post["channel_id"] == mm.dm and not post["edit_at"] and not post["delete_at"]
                )
                require("```" not in post["message"])
                require(expected in post["message"] and "AT18_PROBE" not in post["message"])
                return post
            await asyncio.sleep(0.25)
    raise TimeoutError


async def check_direct_assignment(mm, router, transport, roster):
    # No pinned rooms. A valid-looking request outside the DM is still ineligible.
    old = roster.read_bytes()
    others = (mm.group, mm.public)
    posts = [await mm.post("@Dev AT18_PROBE", channel=ch) for ch in others]
    await transport.wait_for({("posted", p["id"]) for p in posts})
    await check_private_targets(mm, router, roster, old)
    for ch in others:
        require(not any(p["user_id"] == mm.bot and not p["type"] for p in await mm.posts(ch)))
    with closing(sqlite3.connect(router.settings.ledger.as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("SELECT count(*) FROM jobs").fetchone() == (0,))
        require(db.execute("SELECT count(*) FROM approvals").fetchone() == (0,))
    require(router.active is None and roster.read_bytes() == old)
    phase(
        "DM-only assignment rejected unknown, multiple and disabled roles. Outside DM replies=0 jobs=0 approvals=0"
    )


async def check_private_targets(mm, router, roster, old):
    try:
        for name, expected in (
            ("@Auditor", "担当を確認できず"),
            ("＠ミオ、＠タクミ", "1人を指名"),
            ("@Research", "無効"),
        ):
            if name == "@Research":
                data = json.loads(old)
                next(row for row in data["employees"] if row["id"] == "Research")["enabled"] = False
                roster.write_text(json.dumps(data), encoding="utf-8")
            root = (await mm.post(name + " AT18_PROBE"))["id"]
            post = await owner_reply(mm, root, expected)
            require("作業は開始していません" in post["message"])
            require(router.ledger.latest(Scope(mm.site, mm.owner, mm.dm, root)) is None)
    finally:
        roster.write_bytes(old)


async def exercise(mm, router, qa, repo):
    # Direct-channel setup may create a system post attributed to the new bot.
    initial = await mm.posts()
    observed = {post["id"] for post in initial}
    phase(f"posts before the first request={len(observed)}")
    root = (await mm.post(QUESTION + "\n```python exact\n" + DEV + "\n```"))["id"]
    scope = Scope(mm.site, mm.owner, mm.dm, root)
    phases = []
    ledger = router.ledger

    async def receive(prefix):
        async with asyncio.timeout(125):
            for _ in range(240):
                for post in reversed(await mm.posts()):
                    if post["user_id"] != mm.bot or post["id"] in observed:
                        continue
                    if post["root_id"] != root or post["channel_id"] != mm.dm:
                        phase("unexpected reply destination")
                        raise ValueError
                    require(not post["edit_at"] and not post["delete_at"] and not post.get("type"))
                    observed.add(post["id"])
                    body = await dm_body(mm, post)
                    if body.startswith(("Research が", "Dev が", "QA が")):
                        phases.append(body.split()[0])
                    if body.startswith(prefix):
                        return post, body
                    if "!approve " in body or re.match(
                        r"^(?:FAILED|CANCELLED|EXPIRED|UNKNOWN|DONE)　J-", body
                    ):
                        category = "other"
                        for marker, label in (
                            ("引き継ぎ要約", "handoff-summary"),
                            ("モデル", "model"),
                            ("対象版", "revision-or-input"),
                            ("未提出", "not-submitted"),
                            ("上限", "budget"),
                        ):
                            if marker in body:
                                category = label
                                break
                        phase(f"unexpected reply category={category}")
                        raise RuntimeError("unexpected state")
                await asyncio.sleep(0.5)
        raise TimeoutError

    phase("Research via Chromium and first owner vote")
    dev_request, _ = await receive("承認待ち　Dev ")
    dev = await checked_vote(mm, dev_request, DEV)
    require(ledger.latest(scope).state == "WAITING" and phases == ["Research", "Dev"])
    (working,) = (router.settings.home / "cases").glob("case-*/Dev-*/settings.json")
    require(working.read_bytes() == INITIAL)
    competing = (await mm.post("@QA 別の案件を確認してください"))["id"]
    busy = await owner_reply(mm, competing, "処理中です")
    observed.add(busy["id"])
    require(ledger.latest(Scope(mm.site, mm.owner, mm.dm, competing)) is None)
    require(ledger.latest(scope).state == "WAITING" and working.read_bytes() == INITIAL)
    phase("second request deferred without a new job while the first awaited approval")
    await mm.post("!approve " + dev, root)
    phase("QA approval must be separate and read-only")
    qa_post, _ = await receive("承認待ち　QA ")
    qa_token = await checked_vote(mm, qa_post, qa)
    _, qa_request = await approval_files(mm, qa_post)
    job = ledger.latest(scope)
    refs = ledger.artifacts(job.job_id)
    require(
        len(refs) == 2
        and refs[1] in qa_request
        and qa_token != dev
        and "読み取り専用" in qa_request
    )
    require(job.state == "WAITING" and phases == ["Research", "Dev", "QA"])
    await mm.post("!approve " + dev, root)
    await receive("このスレッドに有効な確認番号がありません")
    require(ledger.latest(scope).state == "WAITING")
    await mm.post("!approve " + qa_token, root)
    phase("same thread result and sealed review")
    _, message = await receive("DONE　J-" + job.job_id)
    refs = ledger.artifacts(job.job_id)
    require(len(refs) == 3 and all(ref in message for ref in refs))
    require(
        all(label in message for label in ["未確認事項", "本人の判断", "LOGIN_TIMEOUT　DONE", "30"])
    )
    await mm.post("!status", root)
    status, details = await receive(f"J-{job.job_id} DONE")
    require(status["props"].get("ghostco_kind") == "status")
    require("モデル3/24回" in details and "!review" in details)
    text = review(router.settings.home, job.job_id, refs[1], require_submitted=True)
    require("合格 " + refs[2] in text and '+{"login_timeout_seconds":30}' in text)
    require((repo / "settings.json").read_bytes() == INITIAL)
    require({p.name for p in repo.iterdir()} == {".git", "settings.json"})
    with closing(sqlite3.connect(router.settings.ledger.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            "SELECT run_id,step FROM approvals WHERE job_id=? ORDER BY step", (job.job_id,)
        ).fetchall()
        require(db.execute("SELECT count(*) FROM jobs").fetchone() == (1,))
    require(
        [x[1] for x in rows] == [2, 3]
        and all(router.host.lookup(x[0]).state == "DONE" for x in rows)
    )
    require(ledger.latest(scope).state == "DONE" and ledger.latest(scope).calls == 3)


async def run(mm, folder, endpoint):
    repo, roster, checks = fixture(folder)
    home = folder / "state"
    Engine(home).save("public", "", True)
    settings = Settings(home, repo, mm.site, mm.owner, mm.token)
    transport = ObservedTransport(mm)
    model = Model(ModelConfig(endpoint, MODEL))
    host = Host(home / "host")
    ledger = Ledger(settings.ledger)
    with instance_lock(home, repo):
        router = Router(settings, ledger, host, model, transport, team=(roster, checks))
        task = asyncio.create_task(transport.serve(router.handle))
        try:
            await asyncio.wait_for(transport.ready.wait(), 15)
            await check_direct_assignment(mm, router, transport, roster)
            async with document(folder) as visits:
                await exercise(mm, router, json.loads(checks.read_bytes())["LOGIN_TIMEOUT"], repo)
                require(visits == ["/observations"])
        except Exception:
            if router.active:
                job = ledger.get(router.active.job_id)
                phase(f"active step={job.step} calls={job.calls} state={job.state}")
            with closing(sqlite3.connect(settings.ledger.as_uri() + "?mode=ro", uri=True)) as db:
                print("job states", db.execute("SELECT state,step,calls FROM jobs").fetchall())
            raise
        finally:
            await router.close()
            await transport.close()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            host.close()


async def main():
    require(sys.platform == "linux" and os.geteuid() != 0)
    docker("pull", IMAGE, timeout=180)
    with tempfile.TemporaryDirectory(prefix="team-lab-") as d, ollama() as (cid, endpoint):
        async with lab() as mm, asyncio.timeout(410):
            await run(mm, Path(d).resolve(), endpoint)
            require(completions(cid) == 3)
    print(
        "PASS team https_reads=1 model_calls=3 independent_votes=2 replay_refused=true "
        "host_done=2 sealed_refs=3 read_only_qa=true original_unchanged=true rejected_targets=3 outside_replies=0 competing_jobs=0"
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - no bodies or credentials in diagnostics
        trace = exc.__traceback__
        lines = []
        for _ in range(24):
            if not trace:
                break
            if trace.tb_frame.f_code.co_filename == __file__:
                lines.append(trace.tb_lineno)
            trace = trace.tb_next
        raise SystemExit(f"FAIL team {type(exc).__name__} at {lines}") from None
