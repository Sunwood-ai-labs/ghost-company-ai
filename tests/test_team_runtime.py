"""Exercise owner DM approvals through the real router, ledger, Git and host."""

import asyncio
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ghostco.cli import serve
from ghostco.config import Settings
from ghostco.host import Host
from ghostco.ledger import BudgetExceeded, Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import ModelConfig, Proposal
from ghostco.router import Router

ROSTER = Path(__file__).resolve().parents[1] / "examples/roster.example.json"
DOCKER = unittest.skipUnless(os.getenv("GHOSTCO_TEST_DOCKER") == "1", "requires Docker")
CHECK = """from pathlib import Path
from unittest.mock import patch
mounts = Path('/proc/self/mountinfo').read_text().splitlines()
options = next(line.split()[5] for line in mounts if line.split()[4] == '/work')
assert 'ro' in options.split(',')
target = Path('value.txt')
try:
    target.write_text('tampered')
except OSError:
    pass
else:
    raise AssertionError('QA could write')
assert target.read_text() == 'fixed'
"""


class Chat:
    def __init__(self):
        self.messages = []
        self.events = asyncio.Queue()

    async def send(self, channel, root, text, *, approval=False):
        assert (channel, root) == ("dm", "root")
        self.messages.append(text)
        if approval or "　J-" in text:
            self.events.put_nowait(text)


class Browser:
    def select(self, profile):
        assert profile == "work"
        return profile

    async def ask(self, selection, question, answer, *, include_source=True):
        return await answer(question, "登録資料")


class Model:
    def __init__(self, values):
        self.values = iter(values)
        self.handoffs = []

    async def read(self, question, body):
        assert body == "登録資料"
        return "設定値が不正です"

    async def propose(self, instructions, messages, *, after_success=False):
        assert after_success == (len(messages) > 1)
        if len(messages) == 1:
            self.handoffs.append(messages[0]["content"])
            value = next(self.values)
            return Proposal("設定を変更", f"open('value.txt', 'w').write({value!r})")
        return Proposal("設定を変更しました")


class TeamRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        repo = base / "project"
        repo.mkdir()
        self.original = repo / "value.txt"
        self.original.write_bytes(b"base")
        for args in (["init", "-q"], ["add", "value.txt"], ["commit", "-qm", "fixture"]):
            subprocess.run(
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
                cwd=repo,
                check=True,
                timeout=5,
            )
        self.original.write_bytes(b"uncommitted")
        self.settings = Settings(base / "home", repo, "demo", "owner", "")
        self.host = Host(self.settings.home / "host")
        self.addCleanup(self.host.close)
        self.ledger = Ledger(self.settings.ledger)
        self.checks = base / "checks.json"
        self.checks.write_text(json.dumps({"VALUE": CHECK}))
        self.chat = Chat()
        self.tokens = []
        self.workspaces = set()
        self.votes = 0

    async def start(self, *values):
        self.model = Model(values)
        self.router = Router(
            self.settings,
            self.ledger,
            self.host,
            self.model,
            self.chat,
            browser=Browser(),
            team=(ROSTER, self.checks),
        )
        self.addAsyncCleanup(self.router.close)
        await self.router.handle(Post("root", "dm", "root", "設定を直して"))
        self.run = self.router.active

    async def vote(self, token, action="approve"):
        self.votes += 1
        await self.router.handle(Post(f"vote{self.votes}", "dm", "root", f"!{action} {token}"))

    async def approval(self, role):
        text = await asyncio.wait_for(self.chat.events.get(), 30)
        self.assertIn(f"承認待ち　{role} ", text)
        token = re.search(r"!approve ([0-9a-f]{8})", text)[1]
        self.assertNotIn(token, self.tokens)
        req = self.run.pending.request
        self.assertEqual(req.readonly, role == "QA")
        self.assertNotEqual(req.workspace, self.settings.workspace)
        self.assertNotIn(req.workspace, self.workspaces)
        self.workspaces.add(req.workspace)
        if role == "QA":
            self.assertEqual(req.code, CHECK)
            self.assertIn("読み取り専用", text)
        invalid = self.tokens[-1] if self.tokens else f"{int(token, 16) ^ 1:08x}"
        await self.vote(invalid)
        self.assertIn("有効な確認番号がありません", self.chat.messages[-1])
        self.assertEqual(self.ledger.get(self.run.job_id).state, "WAITING")
        self.assertFalse(self.run.pending.choice.done())
        self.assertIsNone(self.host.lookup(req.run_id))
        self.tokens.append(token)
        return req

    async def finish(self, state, step):
        await asyncio.wait_for(self.run.task, 30)
        job = self.ledger.get(self.run.job_id)
        report = self.chat.messages[-1]
        self.assertEqual((job.state, job.step), (state, step), report)
        self.assertTrue(report.startswith(state), report)
        self.assertEqual(self.original.read_bytes(), b"uncommitted")
        self.assertEqual({p.name for p in self.settings.workspace.iterdir()}, {".git", "value.txt"})
        return report

    async def test_budget_expiry_reports_confirmed_work_and_remaining_roles(self):
        await self.start("fixed")
        with patch.object(self.model, "propose", side_effect=BudgetExceeded("limit")):
            report = await self.finish("EXPIRED", 2)
        refs = self.ledger.artifacts(self.run.job_id)
        self.assertEqual(len(refs), 1)
        self.assertIn(refs[0], report)
        self.assertIn("Research", report)
        self.assertIn("Dev", report)
        self.assertIn("QA", report)
        self.assertIn("未完了", report)
        self.assertNotIn("!approve", report)

    async def test_roster_error_identifies_the_field_without_private_values(self):
        roster = self.checks.with_name("roster.json")
        data = json.loads(ROSTER.read_text(encoding="utf8"))
        data["employees"][1]["enabled"] = False
        data["employees"][1]["environment_id"] = "do-not-disclose"
        roster.write_text(json.dumps(data), encoding="utf8")
        with patch(__name__ + ".ROSTER", roster):
            await self.start("fixed")
            report = await self.finish("FAILED", 1)
        self.assertIn("Dev", report)
        self.assertIn("enabled", report)
        self.assertNotIn("do-not-disclose", report)
        self.assertFalse(self.model.handoffs)
        self.assertEqual(self.ledger.get(self.run.job_id).calls, 0)

    async def test_startup_keeps_status_available_with_a_missing_role(self):
        cfg = Settings(
            self.settings.home, self.settings.workspace, "https://fixture.invalid", "o" * 26, ""
        )
        scope = Scope(cfg.site, cfg.owner, "dm", "root")
        job = self.ledger.receive(scope, "root", str(cfg.workspace))
        self.ledger.begin(job.job_id)
        self.ledger.finish(job.job_id, "DONE")
        self.ledger.delivery(job.job_id, "result", False)
        ModelConfig("http://127.0.0.1:8080/v1", "fixture").save(cfg.home)
        roster = self.checks.with_name("missing.json")
        data = json.loads(ROSTER.read_text(encoding="utf8"))
        data["employees"].pop()
        roster.write_text(json.dumps(data), encoding="utf8")

        class Offline(Chat):
            async def serve(self, handle):
                await handle(Post("status", "dm", "root", "!status"))

            async def close(self):
                pass

        chat = Offline()
        warning = io.StringIO()
        with (
            patch("ghostco.cli.Mattermost", return_value=chat),
            patch.object(Path, "home", return_value=cfg.home.parent),
            redirect_stderr(warning),
            redirect_stdout(io.StringIO()),
        ):
            await serve(cfg, (roster, self.checks))
        self.assertIn("QA", warning.getvalue())
        self.assertEqual(len(chat.messages), 1)
        self.assertIn(job.job_id, chat.messages[0])
        self.assertIn("DONE", chat.messages[0])
        self.assertIn("失敗", chat.messages[0])
        self.assertEqual(self.ledger.latest(scope).calls, 0)

    async def test_forged_vote_then_owner_rejection(self):
        await self.start("fixed")
        req = await self.approval("Dev")
        await self.vote(self.tokens[-1], "reject")
        report = await self.finish("FAILED", 2)
        self.assertIn("QA は未実施", report)
        self.assertEqual(self.host.lookup(req.run_id).state, "CANCELLED")
        self.assertEqual((req.workspace / "value.txt").read_bytes(), b"base")

    async def exercise(self, *values):
        await self.start(*values)
        runs = []
        for value in values:
            dev = await self.approval("Dev")
            await self.vote(self.tokens[-1])
            qa = await self.approval("QA")
            self.assertEqual(self.host.lookup(dev.run_id).state, "DONE")
            self.assertEqual((qa.workspace / "value.txt").read_text(), value)
            patch = re.search(r"引き継ぎ (P[0-9a-f]{63})", qa.context)[1]
            runs.append((qa, patch, value == "fixed"))
            await self.vote(self.tokens[-1])
        report = await self.finish(
            "DONE" if values[-1] == "fixed" else "FAILED", 1 + 2 * len(values)
        )
        cases = self.settings.home / "cases"
        records = {
            path.stem: json.loads(path.read_bytes())["payload"]
            for path in cases.glob("case-*/T*.json")
        }
        self.assertEqual(len(records), len(values))
        self.assertEqual(len(self.model.handoffs), len(values))
        for qa, patch, passed in runs:
            self.assertEqual(self.host.lookup(qa.run_id).state, "DONE" if passed else "FAILED")
            self.assertIn(patch, report)
            refs = [ref for ref, data in records.items() if data["patch_ref"] == patch]
            self.assertEqual(len(refs), 1)
            self.assertIn(refs[0], report)
            self.assertIs(records[refs[0]]["passed"], passed)
        return report

    @DOCKER
    async def test_independent_readonly_qa(self):
        report = await self.exercise("fixed")
        self.assertIn("必須検査はすべて合格", report)

    @DOCKER
    async def test_two_failed_checks_stop_after_one_rework(self):
        report = await self.exercise("wrong", "still wrong")
        self.assertIn("不合格", self.model.handoffs[1])
        self.assertEqual(report.count("検査 VALUE　FAILED"), 2)
        self.assertIn("再修正は行いません", report)

    async def test_changed_qa_copy_after_prompt_never_executes(self):
        # Only the fixed Dev fixture needs to run. QA must never reach Host.execute.
        self.host = Host(self.settings.home / "fixture-host", unsafe_local=True)
        self.addCleanup(self.host.close)
        await self.start("fixed")
        dev = await self.approval("Dev")
        await self.vote(self.tokens[-1])
        qa = await self.approval("QA")
        self.assertEqual(self.host.lookup(dev.run_id).state, "DONE")
        candidate = qa.workspace / "value.txt"
        self.assertEqual(candidate.read_bytes(), b"fixed")
        candidate.write_bytes(b"other")
        with patch.object(self.host, "execute", wraps=self.host.execute) as execute:
            await self.vote(self.tokens[-1])
            report = await self.finish("FAILED", 3)
            execute.assert_not_called()
        self.assertEqual(self.host.lookup(qa.run_id).state, "CANCELLED")
        self.assertNotIn("必須検査はすべて合格", report)
        self.assertFalse(list((self.settings.home / "cases").glob("case-*/T*.json")))
        self.assertFalse(any(ref.startswith("T") for ref in self.ledger.artifacts(self.run.job_id)))
