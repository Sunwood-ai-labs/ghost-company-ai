"""Run a real private request and replay its received frame across session boundaries."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
import tempfile
import traceback
from contextlib import asynccontextmanager, closing
from pathlib import Path

from ghostco.config import Settings
from ghostco.host import Host
from ghostco.ledger import Ledger, Scope
from ghostco.model import Proposal
from ghostco.router import Router
from tools.drive_evidence import checked_vote, record
from tools.lab_mattermost import ObservedTransport, check, lab, reject_sources
from tools.lab_office import until

REQUEST = "Append the word once to count.txt"
SOURCE = "with open('count.txt', 'a', encoding='utf-8') as f:\n    f.write('once')"


class Fixed:
    async def propose(self, instructions, messages, **options):
        if options.get("after_success"):
            return Proposal("recorded")
        check(messages[-1]["content"] == REQUEST, "unexpected request")
        return Proposal("Append the marker once", SOURCE)


def check_records(ledger, host, *, finished):
    with closing(sqlite3.connect(ledger, timeout=2)) as db:
        jobs = db.execute("SELECT state,calls FROM jobs").fetchall()
        approvals = db.execute("SELECT consumed IS NOT NULL FROM approvals").fetchall()
    with closing(sqlite3.connect(host, timeout=2)) as db:
        runs = db.execute("SELECT state FROM receipts").fetchall()
    if finished:
        print(
            "DM totals",
            len(jobs),
            len(approvals),
            len(runs),
            "completed jobs",
            jobs.count(("DONE", 2)),
            "successful executions",
            runs.count(("DONE",)),
            flush=True,
        )
    check(jobs == ([("DONE", 2)] if finished else []), "unexpected jobs")
    check(approvals == ([(1,)] if finished else []), "unexpected approvals")
    check(runs == ([("DONE",)] if finished else []), "unexpected executions")


async def check_replies(mm, posts, root, *, delivered=True):
    kinds = {"approval", "progress"}
    if delivered:
        kinds.add("result")
    check(len(posts) == len({p["id"] for p in posts}) == len(kinds), "unexpected bot post count")
    check({p["props"].get("ghostco_kind") for p in posts} == kinds, "missing or repeated stage")
    for p in posts:
        check(
            p["channel_id"] == mm.dm
            and p["root_id"] == root
            and not p["edit_at"]
            and not p["delete_at"]
            and "```" not in p["message"],
            "reply destination or integrity",
        )
        kind = p["props"]["ghostco_kind"]
        if kind == "approval":
            check(p["message"].startswith("承認待ち　Dev "), "unexpected approver")
            await checked_vote(mm, p, SOURCE)
        else:
            body = await record(mm, p)
            check(p["props"].get("ghostco_drive") and body != p["message"], "missing report")
            if kind == "progress":
                check(
                    body.startswith("Dev　プログラムの結果 DONE")
                    and p["message"] == "実行結果と変更の記録を保存しました。",
                    "unexpected progress",
                )
            else:
                check(
                    body.startswith("DONE　J-") and p["message"] == "作業が完了しました。",
                    "unexpected result",
                )


class Session(ObservedTransport):
    def __init__(self, mm):
        super().__init__(mm)
        self.received = {}
        self.barrier = asyncio.Event()
        self.dm_channel = mm.dm
        self.dm_root = None
        self.failure_statuses = []
        self._client.event_hooks["request"].append(self.drop_final_auth)
        self._client.event_hooks["response"].append(self.record_rejection)

    async def drop_final_auth(self, request):
        # An empty message is not guaranteed to be rejected. Remove credentials
        # from exactly one result POST without changing its contents or address.
        if (
            self.dm_root is None
            or request.method != "POST"
            or str(request.url) != self._api + "/posts"
        ):
            return
        payload = json.loads(request.content)
        if (
            payload.get("channel_id") == self.dm_channel
            and payload.get("root_id") == self.dm_root
            and payload.get("props", {}).get("ghostco_kind") == "result"
            and payload.get("message") == "作業が完了しました。"
        ):
            self.dm_root = None
            request.extensions["ghostco_lost_result"] = True
            del request.headers["Authorization"]

    async def record_rejection(self, response):
        if response.request.extensions.get("ghostco_lost_result"):
            self.failure_statuses.append(response.status_code)

    async def _posted(self, event):
        post = await super()._posted(event)
        if post:
            self.received[post.post_id] = event
        elif event.get("event") == "posted":
            raw = event["data"]["post"]
            body = json.loads(raw) if isinstance(raw, str) else raw
            if body["message"] == "end of negative cases":
                self.barrier.set()
        return post

    async def replay(self, router, event):
        # Inject the original received frame at the same production parser. The
        # client still verifies the post, owner and destination against live REST.
        post = await self._posted(event)
        check(post is not None, "source no longer matches")
        await router.handle(post)
        check(router.active is None, "duplicate request was accepted")

    async def reconnect(self):
        self.ready.clear()
        await self._socket.close()
        await asyncio.wait_for(self.ready.wait(), 20)


@asynccontextmanager
async def listen(mm, cfg):
    transport = Session(mm)
    db = Ledger(cfg.ledger)
    db.recover()
    host = Host(cfg.home / "host")
    router = Router(cfg, db, host, Fixed(), transport)

    async def receive(post):
        await transport.receive(post)
        await router.handle(post)

    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(transport.serve(receive))
            try:
                await asyncio.wait_for(transport.ready.wait(), 20)
                yield transport, router
            finally:
                await router.close()
                await asyncio.wait_for(transport.close(), 12)
    finally:
        host.close()


def prepare_workspace(folder: Path) -> Path:
    # A fresh child of a private TemporaryDirectory, never an existing checkout.
    # The isolated container writes as uid 65534. Its mount excludes home and the ledger.
    work = folder / "work"
    work.mkdir()
    work.chmod(0o777)
    return work


async def exercise(mm, folder):
    work = prepare_workspace(folder)
    cfg = Settings(folder / "home", work, mm.site, mm.owner, mm.token)
    host = cfg.home / "host" / "host.sqlite3"
    result = work / "count.txt"
    channels = (mm.foreign, mm.public, mm.group, mm.dm)

    async def replies():
        return [
            p
            for channel in channels
            for p in await mm.posts(channel)
            if p["user_id"] == mm.bot and not p["type"] and p["id"] not in baseline
        ]

    baseline = set()
    baseline = {p["id"] for p in await replies()}
    seed = await mm.post("pending edit")
    legacy = await mm.post(REQUEST)
    previous = {"event": "posted", "data": {"channel_type": "D", "post": json.dumps(legacy)}}
    check(Ledger(cfg.ledger).import_posts(mm.site, mm.owner, [legacy["id"]]) == 1, "old receipt")
    hook = await mm.api(
        "/hooks/incoming",
        {"channel_id": mm.public, "display_name": "Boundary", "channel_locked": False},
    )

    async with listen(mm, cfg) as (transport, router):
        await reject_sources(mm, transport, seed, hook, REQUEST)
        await mm.post("end of negative cases", channel=mm.group)
        await asyncio.wait_for(transport.barrier.wait(), 10)
        check(not transport.accepted and router.active is None, "unregistered source accepted")
        await transport.replay(router, previous)
        check_records(cfg.ledger, host, finished=False)
        check(not await replies() and not list(work.iterdir()), "negative case produced output")
        print(
            "PASS DM only stranger=0 group=0 public=0 hook=0 edit=0 jobs=0 executions=0 replies=0",
            flush=True,
        )

        root = (await mm.post(REQUEST))["id"]

        async def pending():
            prompts = [p for p in await replies() if "!approve " in p["message"]]
            return prompts[0] if len(prompts) == 1 else None

        prompt = await until(pending, 20)
        check(
            prompt["channel_id"] == mm.dm and prompt["root_id"] == root and not result.exists(),
            "approval scope",
        )
        ticket = await checked_vote(mm, prompt, SOURCE)
        event = transport.received[root]
        check(router.active is not None, "missing pending job")
        task = router.active.task
        # Redeliver while the first request still owns the approval.
        repeated = await transport._posted(event)
        check(repeated and repeated.post_id == root, "wrong post")
        await router.handle(repeated)
        check(
            router.active and router.active.task is task and not result.exists(),
            "duplicate changed pending job",
        )
        await mm.post("!approve " + ticket, root=root)
        await asyncio.wait_for(asyncio.shield(task), 75)
        check_records(cfg.ledger, host, finished=True)
        await check_replies(mm, await replies(), root)
        await transport.reconnect()
        await transport.replay(router, event)
    async with listen(mm, cfg) as (fresh, router):
        await fresh.replay(router, event)
        await fresh.replay(router, previous)
        await check_replies(mm, await replies(), root)
        check_records(cfg.ledger, host, finished=True)
        check(
            result.read_bytes() == b"once" and list(work.iterdir()) == [result],
            "unexpected file effect",
        )
    print(
        "PASS replay pending=1 reconnect=1 restart=1 legacy_jobs=0 jobs=1 approvals=1 executions=1 append=1",
        flush=True,
    )


async def lost_result(mm, folder):
    """A real rejection affects only delivery. Reload and query the same DM."""
    folder.mkdir()
    work = prepare_workspace(folder)
    result = work / "count.txt"
    cfg = Settings(folder / "home", work, mm.site, mm.owner, mm.token)
    host = cfg.home / "host" / "host.sqlite3"

    async def thread():
        return [
            p
            for p in await mm.posts(mm.dm)
            if p["root_id"] == root and p["user_id"] == mm.bot and not p["type"]
        ]

    async with listen(mm, cfg) as (transport, router):
        root = (await mm.post(REQUEST))["id"]
        scope = Scope(mm.site, mm.owner, mm.dm, root)

        async def prompt():
            items = [p for p in await thread() if "!approve " in p["message"]]
            return items[0] if len(items) == 1 else None

        ticket = await checked_vote(mm, await until(prompt, 20), SOURCE)
        check(not result.exists() and router.active is not None, "unexpected early effect")
        task = router.active.task
        transport.dm_root = root
        await mm.post("!approve " + ticket, root=root)
        await asyncio.wait_for(asyncio.shield(task), 75)
        messages = await thread()
        print(
            "Scoped delivery",
            transport.failure_statuses,
            "stored messages",
            len(messages),
            flush=True,
        )
        check(transport.failure_statuses == [401] and len(messages) == 2, "no delivery failure")
        await check_replies(mm, messages, root, delivered=False)
        event = transport.received[root]
        job = router.ledger.latest(scope)
        check(
            job.state == "DONE" and job.delivery_ok is False and job.delivery_kind == "result",
            "missing failed delivery receipt",
        )
    async with listen(mm, cfg) as (fresh, router):
        await fresh.replay(router, event)
        await mm.post("!status", root=root)

        async def status():
            return [
                await record(mm, p)
                for p in await thread()
                if p["props"].get("ghostco_kind") == "status"
                and p["props"].get("ghostco_drive")
                and "```" not in p["message"]
            ]

        items = await until(status, 20)
        check(
            len(items) == 1
            and f"J-{job.job_id} DONE" in items[0]
            and "配送 result 失敗" in items[0]
            and "追加 count.txt" in items[0],
            "status lost delivery or changes",
        )
        check(len(await thread()) == 3 and result.read_bytes() == b"once", "unexpected repeat")
        check_records(cfg.ledger, host, finished=True)
    print("PASS DM result HTTP=401 restart=1 status=DONE delivery=failed append=1", flush=True)


async def main():
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1"
    with tempfile.TemporaryDirectory(prefix="dm-only-") as folder:
        async with lab() as mm, asyncio.timeout(265):
            base = Path(folder).resolve()
            await exercise(mm, base)
            await lost_result(mm, base / "failed-delivery")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:  # noqa: BLE001 - omit site, IDs, prompts and credentials

        def fail(exc):
            if isinstance(exc, ExceptionGroup):
                for child in exc.exceptions:
                    fail(child)
            else:
                frames = [
                    (f.name, f.lineno)
                    for f in traceback.extract_tb(exc.__traceback__)
                    if f.filename == __file__
                ]
                print("FAIL direct", type(exc).__name__, frames, file=sys.stderr)

        fail(error)
        sys.exit(1)
