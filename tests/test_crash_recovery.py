"""AT-09 / AT-24. Crash an isolated listener, then replay through a fresh router."""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ghostco.config import Settings
from ghostco.host import Host, _docker
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import Proposal
from ghostco.router import Router

ROOT = Path(__file__).resolve().parents[1]
POST = Post("root", "dm", "root", "追記して")
SCOPE = Scope("site", "owner", "dm", "root")
CRASH = 73
DOCKER_ENABLED = sys.platform == "linux" and os.getenv("GHOSTCO_TEST_DOCKER") == "1"
DOCKER_PHASE = "docker_dev_append"


def settings(base):
    return Settings(base / "home", base / "work", "site", "owner", "")


class Fixture:
    """Synthetic chat, model and registered document. Record observable calls across restarts."""

    def __init__(self, base, phase=None):
        self.base = base
        self.phase = phase
        self.messages = []
        self.ticket = asyncio.Queue()

    def record(self, event):
        with (self.base / "events").open("a", encoding="utf8") as log:
            print(event, file=log)

    def boundary(self, phase):
        if phase == self.phase:
            self.record(phase)
            os._exit(CRASH)

    async def send(self, channel, root, text, *, approval=False):
        if text.startswith("DONE　J-"):
            self.boundary("delivery")
            self.record("delivered")
        self.messages.append(text)
        if text.startswith("QA が"):
            self.record("qa")
        if approval:
            self.record("approval")
            token = re.search(r"!approve ([0-9a-f]{8})", text)[1]
            (self.base / "token").write_text(token)
            self.ticket.put_nowait(token)

    def select(self, profile):
        return profile

    async def ask(self, selection, question, answer, *, include_source=True):
        return await answer(question, "資料")

    async def read(self, question, body):
        self.record("research")
        return "追記が必要です"

    async def propose(self, instructions, messages, *, after_success=False):
        self.record("model")
        if len(messages) == 1:
            return Proposal("追記", "with open('counter', 'a') as f: f.write('x')")
        return Proposal("追記済み")

    def router(self, db, host, team):
        paths = (ROOT / "examples/roster.example.json", self.base / "checks.json")
        return Router(
            settings(self.base), db, host, self, self, browser=self, team=paths if team else None
        )


async def crash(base, phase):
    docker = phase == DOCKER_PHASE
    if docker and not DOCKER_ENABLED:
        raise RuntimeError("requires opt-in Linux Docker")
    fixture = Fixture(base, phase)

    class CrashLedger(Ledger):
        def receive(self, *args):
            job = super().receive(*args)
            fixture.boundary("receipt")
            return job

    class CrashHost(Host):
        async def execute(self, request, timeout):
            fixture.boundary("before_permission")
            fixture.record("execute")
            return await super().execute(request, min(35 if docker else 5, timeout))

        async def _launch(self, req, deadline, stop, cli=None, cid=""):
            result = await super()._launch(req, deadline, stop, cli, cid)
            if docker and result.state == "DONE":
                # Docker inspect has confirmed exit 0. No receipt or QA handoff yet.
                if not cid or (req.workspace / "counter").read_bytes() != b"x":
                    raise AssertionError("missing container or Dev append")
                fixture.boundary(DOCKER_PHASE)
            return result

        async def _run(self, *args):
            fixture.boundary("after_permission")
            return await super()._run(*args)

        def _save(self, run_id, result):
            # The program has exited, but its terminal receipt has not committed.
            if result.state == "DONE":
                fixture.boundary("append")
                fixture.boundary("dev_append")
            return super()._save(run_id, result)

    config = settings(base)
    db = CrashLedger(config.ledger)
    host = CrashHost(config.home / "host", unsafe_local=not docker)
    router = fixture.router(db, host, phase in ("dev_append", DOCKER_PHASE))
    await router.handle(POST)
    task = router.active.task
    token = await asyncio.wait_for(fixture.ticket.get(), 8)
    req = router.active.pending.request
    (base / "binding").write_text(
        json.dumps([token, True, req.run_id, req.request_id, req.code, req.context])
    )
    fixture.boundary("waiting")
    await router.handle(Post("vote", "dm", "root", "!approve " + token))
    await asyncio.wait_for(task, 45 if docker else 8)
    raise AssertionError((phase, fixture.messages))


class CrashRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def cleanup_container(self, base):
        binding = base / "binding"
        if not binding.exists():
            return
        run_id = json.loads(binding.read_text())[2]
        self.assertRegex(run_id, r"^[0-9a-f]{32}$")
        name = "ghostco-" + run_id
        cli = [shutil.which("docker"), "--config", str(base / "docker")]
        query = ["ps", "-aq", "--no-trunc", "--filter", f"name=^/{name}$"]
        cid = await _docker(cli, *query)
        if not cid:
            return
        self.assertRegex(cid, r"^[0-9a-f]{64}$")
        info = json.loads(await _docker(cli, "container", "inspect", cid))[0]
        self.assertEqual(info["Id"], cid)
        self.assertEqual(info["Name"], "/" + name)
        mounts = [Path(m["Source"]) for m in info["Mounts"] if m["Destination"] == "/work"]
        self.assertEqual(len(mounts), 1)
        self.assertTrue(mounts[0].resolve().is_relative_to(settings(base).home / "cases"))
        await _docker(cli, "rm", "-f", cid)
        self.assertEqual(await _docker(cli, *query), "")

    async def exercise(self, phase, expected, writes):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        config = settings(base)
        work = config.workspace
        work.mkdir()
        docker = phase == DOCKER_PHASE
        if docker:
            self.assertTrue(DOCKER_ENABLED)
            self.assertIsNotNone(shutil.which("docker"))
            (base / "docker").mkdir()
            self.addAsyncCleanup(self.cleanup_container, base)
        team = phase in ("dev_append", DOCKER_PHASE)
        if team:
            (base / "checks.json").write_text('{"VALUE":"assert True"}')
            (work / "counter").write_bytes(b"")
            for args in (["init", "-q"], ["add", "counter"], ["commit", "-qm", "fixture"]):
                await asyncio.to_thread(
                    subprocess.run,
                    [
                        "git",
                        "-c",
                        "user.name=Test",
                        "-c",
                        "user.email=test@example.invalid",
                        "-c",
                        "commit.gpgsign=false",
                        *args,
                    ],
                    cwd=work,
                    check=True,
                    timeout=5,
                )
        result = await asyncio.to_thread(
            subprocess.run,
            [sys.executable, "-B", str(Path(__file__).resolve()), str(base), phase],
            cwd=base,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"},
            capture_output=True,
            text=True,
            encoding="utf8",
            timeout=60 if docker else 20,
        )
        self.assertEqual(result.returncode, CRASH, result.stderr)
        events = (base / "events").read_text().splitlines()
        self.assertEqual(events[-1], phase)
        self.assertEqual(events.count("approval"), int(phase != "receipt"))
        self.assertEqual(events.count("execute"), int(phase == "after_permission" or writes))
        self.assertNotIn("qa", events)
        self.assertNotIn("delivered", events)
        if team:
            self.assertEqual(events.count("research"), 1)
            self.assertEqual((work / "counter").read_bytes(), b"")
        db = Ledger(config.ledger)
        host = Host(config.home / "host", unsafe_local=not docker)
        self.addCleanup(host.close)
        original = db.latest(SCOPE)
        self.assertEqual(
            original.state,
            {
                "receipt": "RECEIVED",
                "waiting": "WAITING",
                "delivery": "DONE",
            }.get(phase, "RUNNING"),
        )
        receipt = host.lookup(original.run_id) if original.run_id else None
        if phase in ("after_permission", "append", "dev_append", DOCKER_PHASE):
            self.assertEqual(receipt.state, "UNKNOWN")
        elif phase == "delivery":
            self.assertEqual(receipt.state, "DONE")
            self.assertNotEqual(original.delivery_kind, "result")
        else:
            self.assertIsNone(receipt)
        db.recover()
        if docker:
            self.assertEqual(db.latest(SCOPE).state, "UNKNOWN")
            self.assertEqual(len(db.artifacts(original.job_id)), 1)
        if phase != "receipt":
            binding = json.loads((base / "binding").read_text())
            self.assertFalse(db.decide(SCOPE, original.job_id, *binding))
        fixture = Fixture(base)
        router = fixture.router(db, host, team)
        self.addAsyncCleanup(router.close)
        async with asyncio.timeout(10 if docker else 5):
            await router.handle(POST)
            self.assertIsNone(router.active)
            self.assertEqual(fixture.messages, [])
            if phase != "receipt":
                command = "!approve " + (base / "token").read_text()
                await router.handle(Post("replay", "dm", "root", command))
                self.assertIn("有効な確認番号がありません", fixture.messages[-1])
            await router.handle(Post("status", "dm", "root", "!status"))
            status = fixture.messages[-1]
            self.assertIn(f"J-{original.job_id} {expected}", status)
            self.assertEqual(db.latest(SCOPE).state, expected)
            if docker:
                self.assertIn("プログラム DONE", status)
                self.assertEqual(host.lookup(original.run_id).state, "DONE")
                self.assertEqual(len(db.artifacts(original.job_id)), 1)
                await router.handle(POST)
                self.assertIsNone(router.active)
                self.assertEqual(fixture.messages[-1], status)
                self.assertEqual((work / "counter").read_bytes(), b"")
            if expected == "UNKNOWN":
                self.assertIn("保留", status)
                await router.handle(Post("new", "dm", "new", "次の依頼"))
                self.assertIsNone(router.active)
                self.assertIn("結果確認待ち", fixture.messages[-1])
        self.assertEqual((base / "events").read_text().splitlines(), events)
        files = list((config.home / "cases" if team else work).rglob("counter"))
        self.assertEqual([p.read_bytes() for p in files], [b"x"] * writes)

    async def test_at09(self):
        for phase, state, writes in (
            ("receipt", "CANCELLED", 0),
            ("waiting", "CANCELLED", 0),
            ("before_permission", "UNKNOWN", 0),
            ("after_permission", "UNKNOWN", 0),
            ("append", "UNKNOWN", 1),
            ("delivery", "DONE", 1),
        ):
            with self.subTest(phase=phase):
                await self.exercise(phase, state, writes)

    @unittest.skipUnless(DOCKER_ENABLED, "requires opt-in Linux Docker")
    async def test_at24_docker_crash_after_dev_append_before_qa(self):
        await self.exercise(DOCKER_PHASE, "CANCELLED", 1)

    async def test_at24(self):
        await self.exercise("dev_append", "UNKNOWN", 1)


if __name__ == "__main__":
    asyncio.run(crash(Path(sys.argv[1]), sys.argv[2]))
