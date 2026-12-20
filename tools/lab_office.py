"""Opt-in Ubuntu lab for group assignments and private owner approvals."""

import asyncio
import json
import os
import re
import sqlite3
import sys
import tempfile
import traceback
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ghostco import cli
from ghostco.browser.engine import Engine
from ghostco.host import IMAGE
from ghostco.ledger import Scope
from ghostco.mattermost import Mattermost
from ghostco.model import ModelConfig
from ghostco.review import review
from tools.acceptance import require
from tools.drive_evidence import approval_files, checked_vote
from tools.lab_inference import MODEL, completions, ollama, phase
from tools.lab_mattermost import docker, lab
from tools.lab_team import DEV, INITIAL, QUESTION, dm_body, document, fixture

REQUEST = "@all " + QUESTION + "\n```python exact\n" + DEV + "\n```"


class Monitor(Mattermost):
    """Observe the real CLI transport without changing filtering or routing."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ready = asyncio.Event()
        self.handled = set()
        self.frames = set()

    async def _authenticate(self, socket):
        await super()._authenticate(socket)
        self.ready.set()

    async def _posted(self, event):
        result = await super()._posted(event)
        if event.get("event") == "posted":
            raw = event["data"]["post"]
            self.frames.add((json.loads(raw) if isinstance(raw, str) else raw)["id"])
        return result

    async def serve(self, handler):
        self.router = handler.__self__

        async def observed(post):
            await handler(post)
            self.handled.add(post.post_id)

        await super().serve(observed)


async def until(read, seconds=125):
    async with asyncio.timeout(seconds):
        for _ in range(500):
            value = await read()
            if value:
                return value
            await asyncio.sleep(0.25)
    raise TimeoutError


async def exercise(mm, transport, repo, qa):
    router = transport.router
    ledger = router.ledger
    baseline = {
        p["id"] for c in (mm.group, mm.dm, mm.foreign, mm.public) for p in await mm.posts(c)
    }

    async def bot_posts(channel):
        posts = [
            p
            for p in reversed(await mm.posts(channel))
            if p["id"] not in baseline and p["user_id"] == mm.bot
        ]
        require(
            all(
                p["channel_id"] == channel
                and not p["type"]
                and not p["edit_at"]
                and not p["delete_at"]
                for p in posts
            )
        )
        return posts

    async def send(text, root="", token=None):
        post = await mm.post(text, root, mm.group, token)

        async def delivered():
            return post["id"] in (transport.frames if token else transport.handled)

        await until(delivered, 15)
        return post["id"]

    phase("guest mention and group approval rejected")
    guest = await send("@all ログインの待機時間を調べてください。", token=mm.other)
    require(guest not in transport.handled)
    ignored = await send("!approve 00000000")
    for parent in (guest, ignored):
        require(ledger.latest(Scope(mm.site, mm.owner, mm.group, parent)) is None)
    require(not await bot_posts(mm.dm) and not await bot_posts(mm.group))

    phase("CEO group assignment and private topic")
    root = await send(REQUEST)
    scope = Scope(mm.site, mm.owner, mm.group, root)

    async def topic():
        roots = [p["id"] for p in await bot_posts(mm.dm) if not p["root_id"]]
        if roots:
            (topic_id,) = roots
            return topic_id

    dm_root = await until(topic, 15)
    require(dm_root != root and dm_root not in baseline)

    seen = set()

    async def receive(prefix):
        async def read():
            posts = await bot_posts(mm.dm)
            require([p["id"] for p in posts if not p["root_id"]] == [dm_root])
            for p in posts:
                if p["id"] == dm_root or p["id"] in seen:
                    continue
                require(p["root_id"] == dm_root)
                seen.add(p["id"])
                body = await dm_body(mm, p)

                if body.startswith(prefix):
                    return p, body
                require(
                    "!approve " not in body
                    and not re.match(r"^(?:FAILED|CANCELLED|EXPIRED|UNKNOWN|DONE)　J-", body)
                )
            return None

        return await until(read)

    dev_post, _ = await receive("承認待ち　Dev ")
    dev = await checked_vote(mm, dev_post, DEV)
    require(ledger.latest(scope).state == "WAITING")
    (work,) = (router.settings.home / "cases").glob("case-*/Dev-*/settings.json")
    require(work.read_bytes() == INITIAL)
    # Never copy a live ticket into group history, even for the negative test.
    await send("!approve " + ("00000000" if dev != "00000000" else "11111111"), root)
    require(ledger.latest(scope).state == "WAITING" and work.read_bytes() == INITIAL)
    # A valid ticket sent as a new owner DM must not authorize this job.
    wrong = (await mm.post("!approve " + dev))["id"]

    async def wrong_thread_processed():
        return wrong in transport.handled

    await until(wrong_thread_processed, 15)
    require(ledger.latest(scope).state == "WAITING" and work.read_bytes() == INITIAL)
    for post in await bot_posts(mm.dm):
        if post["root_id"] == wrong:
            require("このスレッドに有効な確認番号がありません" in post["message"])
            baseline.add(post["id"])
    phase("Dev approval in owner DM")
    await mm.post("!approve " + dev, dm_root)
    qa_post, _ = await receive("承認待ち　QA ")
    vote = await checked_vote(mm, qa_post, qa)
    _, prompt = await approval_files(mm, qa_post)
    job = ledger.latest(scope)
    refs = ledger.artifacts(job.job_id)
    require(vote != dev and "読み取り専用" in prompt and len(refs) == 2 and refs[1] in prompt)
    require(job.state == "WAITING")
    await mm.post("!approve " + dev, dm_root)
    await receive("このスレッドに有効な確認番号がありません")
    require(ledger.latest(scope).state == "WAITING")
    phase("QA approval in same DM and sealed review")
    await mm.post("!approve " + vote, dm_root)
    _, result = await receive("DONE　J-" + job.job_id)
    refs = ledger.artifacts(job.job_id)
    require(len(refs) == 3 and all(ref in result for ref in refs))
    require(all(word in result for word in ("未確認事項", "本人の判断", "LOGIN_TIMEOUT　DONE")))
    text = review(router.settings.home, job.job_id, refs[1], require_submitted=True)
    require("合格 " + refs[2] in text and '+{"login_timeout_seconds":30}' in text)
    require((repo / "settings.json").read_bytes() == INITIAL)
    require({p.name for p in repo.iterdir()} == {".git", "settings.json"})
    with closing(sqlite3.connect(router.settings.ledger.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            "SELECT run_id,step FROM approvals WHERE job_id=? ORDER BY step", (job.job_id,)
        ).fetchall()
        require(db.execute("SELECT count(*) FROM jobs").fetchone() == (1,))
    require([step for _, step in rows] == [2, 3] and rows[0][0] != rows[1][0])
    require(all(router.host.lookup(run).state == "DONE" for run, _ in rows))
    final = ledger.latest(scope)
    require(final.state == "DONE" and final.calls == 3)

    async def completed():
        posts = await bot_posts(mm.group)
        if posts and "完了" in posts[-1]["message"]:
            return posts
        return None

    posts = await until(completed, 15)
    require(all(p["root_id"] == root for p in posts))
    messages = [p["message"] for p in posts]
    require(all("```" not in msg for msg in messages))
    forbidden = (
        dev,
        vote,
        job.job_id,
        dm_root,
        mm.owner,
        mm.bot,
        mm.third,
        mm.dm,
        mm.group,
        root,
        *refs,
        "!approve",
        "!reject",
        "LOGIN_TIMEOUT",
        "settings.json",
        "login_timeout_seconds",
        "python exact",
        "J-",
        "http",
        "確認番号",
    )
    require(not any(word in msg for msg in messages for word in forbidden))
    require("未完了" not in messages[-1])
    require(not any(re.search(r"[a-z0-9]{26}|[a-f0-9]{8}", msg) for msg in messages))
    progress = iter(messages[:-1])
    require(
        all(
            any(role in msg for msg in progress)
            for role in ("シオリ（調査）", "タクミ（開発）", "ミオ（QA）")
        )
    )
    private = await bot_posts(mm.dm)
    require(all(p["root_id"] == dm_root or p["id"] == dm_root for p in private))
    require(sum("!approve " in p["message"] for p in private) == 2)
    require(not await bot_posts(mm.foreign) and not await bot_posts(mm.public))
    from tools.lab_speakers import request_review

    await request_review(
        mm, mm.group, root, dm_root, refs, '+{"login_timeout_seconds":30}', explicit_page=True
    )
    return root


async def run(mm, folder, endpoint):
    repo, roster, checks = fixture(folder)
    home = folder / "state"
    home.mkdir(mode=0o700)
    Engine(home).save("public", "", True)
    ModelConfig(endpoint, MODEL).save(home)
    rooms = folder / "rooms.json"
    room = {"channel_id": mm.group, "type": "G", "members": [mm.owner, mm.bot, mm.third]}
    phase("read-only room candidate")
    before = {p["id"] for p in await mm.posts(mm.group)}
    cfg = cli.Settings(home, repo, mm.site, mm.owner, mm.token)
    with patch("builtins.print"):
        await cli.room_template(cfg, mm.group, rooms)
    candidate = json.loads(rooms.read_bytes())
    room["members"].sort()
    require(candidate == {"rooms": [room]})
    require({p["id"] for p in await mm.posts(mm.group)} == before)
    try:
        await cli.room_template(cfg, mm.public, folder / "public.json")
    except ValueError:
        require(not (folder / "public.json").exists())
    else:
        raise AssertionError("unexpected public channel export")
    argv = [
        "ghostco",
        "serve",
        "--roster",
        str(roster),
        "--checks",
        str(checks),
        "--office",
        str(rooms),
    ]
    env = dict(mm.cli_env(), GHOSTCO_HOME=str(home), GHOSTCO_WORKSPACE=str(repo))
    started = asyncio.get_running_loop().create_future()

    def monitor(*args, **kwargs):
        transport = Monitor(*args, **kwargs)
        started.set_result(transport)
        return transport

    # Run the real CLI coroutine on the lab's loop so the HTTPS fixture can
    # constrain Chromium and record its requests in this same process.
    tasks = []

    def schedule(coro):
        tasks.append(asyncio.create_task(coro))

    with patch.dict(os.environ, env), patch.object(cli, "Mattermost", monitor):
        with (
            patch.object(sys, "argv", argv),
            patch.object(cli, "asyncio", SimpleNamespace(run=schedule)),
        ):
            require(cli.main() == 0)
        (task,) = tasks
        try:
            done, _ = await asyncio.wait(
                [started, task], timeout=15, return_when=asyncio.FIRST_COMPLETED
            )
            if task in done:
                await task
            require(started in done)
            transport = started.result()
            await asyncio.wait_for(transport.ready.wait(), 20)
            async with document(folder) as visits:
                root = await exercise(
                    mm, transport, repo, json.loads(checks.read_bytes())["LOGIN_TIMEOUT"]
                )
                require(visits == ["/observations"])
            phase("office assignment, private votes and sealed review passed")
            if destination := os.environ.get("GHOSTCO_SCREEN_DIR"):
                from tools.lab_office_screen import capture

                phase("real office thread screen capture")
                try:
                    await capture(mm, mm.group, root, Path(destination))
                except RuntimeError as exc:
                    if re.fullmatch(r"office_[a-z_]+", str(exc)):
                        phase(str(exc))
                    raise
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def main():
    require(sys.platform == "linux" and os.geteuid() != 0)
    docker("pull", IMAGE, timeout=180)
    with tempfile.TemporaryDirectory(prefix="office-lab-") as d, ollama() as (cid, endpoint):
        async with lab() as mm, asyncio.timeout(540):
            await run(mm, Path(d).resolve(), endpoint)
            require(completions(cid) == 3)
    print(
        "PASS office room_candidate=true https_reads=1 model_calls=3 private_votes=2 host_done=2 sealed_refs=3 "
        "guest_refused=true group_votes_ignored=true wrong_dm_refused=true "
        "replay_refused=true original_unchanged=true"
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - no message bodies or credentials
        lines = [
            f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename == __file__
        ]
        raise SystemExit(f"FAIL office {type(exc).__name__} at {lines}") from None
