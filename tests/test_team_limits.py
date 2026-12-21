"""AT-20 / AT-23. Only transport, model, browser and execution host are synthetic."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from ghostco.browser import Browser
from ghostco.browser.engine import Observation
from ghostco.host import Request, Result
from ghostco.ledger import BudgetExceeded, Ledger, Scope
from ghostco.model import Proposal
from ghostco.names import DEFAULT_NAMES
from ghostco.router import Halt, Run
from ghostco.team import TeamCase
from ghostco.workflow import run_team

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ROSTER = EXAMPLES / "roster.example.json"
CHECKS = EXAMPLES / "checks.example.json"
EDIT = Proposal("設定更新", "print('fixture')")
SUMMARY = "待機時間が短い"


class TeamLimits(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.repo = self.home / "repo"
        self.repo.mkdir()
        (self.repo / "settings.json").write_bytes(b"{}")
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        for args in (("init", "-q"), ("add", "."), ("commit", "-qm", "fixture")):
            subprocess.run(
                ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                cwd=self.repo,
                env=env,
                timeout=5,
                check=True,
                capture_output=True,
            )
        self.now = 1000
        self.db = Ledger(self.home / "ledger.db", lambda: self.now)
        self.scope = Scope("fixture", "owner", "dm", "root")
        self.job = self.db.receive(self.scope, "post", str(self.repo)).job_id
        self.prompts = []
        self.summary = SUMMARY
        self.codes = []
        self.executions = []

        async def ask(selection, question, answer, *, include_source=True):
            return await answer(question, "合成ページ本文 PAGE_CANARY")

        async def propose(instructions, messages, **options):
            self.prompts.append(json.dumps([instructions, messages, options], ensure_ascii=False))
            return Proposal("更新済み", None) if options.get("after_success") else EDIT

        def prepare(workspace, code, context, *, readonly):
            n = str(len(self.codes))
            return Request("run" + n, "req" + n, code, context, workspace, readonly, "fixture")

        async def execute(req, left):
            self.executions.append(req.readonly)
            if req.readonly:
                return Result("FAILED", "QA_PRIVATE")
            (req.workspace / "settings.json").write_text(json.dumps({"value": len(self.codes)}))
            return Result("DONE")

        async def reply(scope, text, **options):
            if options["approval"]:
                token = text.split("!approve ")[1].splitlines()[0]
                self.codes.append(token)
                self.assertTrue(self.actor.decide(token, True))
            return True

        self.router = SimpleNamespace(
            transport=None,
            settings=SimpleNamespace(home=self.home, workspace=self.repo),
            ledger=self.db,
            names=DEFAULT_NAMES,
            reply=reply,
            browser=SimpleNamespace(select=str, ask=ask),
            model=SimpleNamespace(
                read=AsyncMock(side_effect=lambda *_: self.summary), propose=propose
            ),
            host=SimpleNamespace(
                image="fixture", prepare=prepare, execute=execute, stop=AsyncMock()
            ),
        )
        self.actor = Run(self.router, self.scope, self.db.begin(self.job))

    def case(self, name=None):
        return TeamCase(
            self.home / "cases",
            self.repo,
            ROSTER,
            name or self.actor.case_id,
            self.job,
            ("LOGIN_TIMEOUT",),
        )

    async def workflow(self):
        return await run_team(self.actor, "待機時間を調整", ROSTER, CHECKS)

    async def test_at23_total_calls_survive_role_changes(self):
        case = self.case()
        await self.actor.stage("Research", "調査")
        summary = await self.actor.research("work", "条件")
        case.research(summary, list(case.checks))
        self.actor.submit(case)
        await self.actor.stage("Dev", "修正")
        for _ in range(23):
            await self.actor.propose("確認", [])
        (case.dev_workspace() / "settings.json").write_bytes(b'{"value":1}')
        case.submit_patch("変更", list(case.checks))
        self.actor.submit(case)
        await self.actor.stage("QA", "検査")
        with self.assertRaises(BudgetExceeded):
            await self.actor.propose("予算境界", [])
        count, rows = self.db.call_history(self.job)
        self.assertEqual(count, 24)
        self.assertEqual([r["role"] for r in rows], ["research"] + ["dev"] * 23)
        self.assertEqual(len(self.prompts), 23)
        self.assertEqual(self.db.get(self.job).step, 3)

    async def test_public_page_heading_and_source_stay_out_of_dev_handoff(self):
        browser = Browser(self.home)
        browser._local.save("public", "", True)
        observation = Observation("docs.example/secret-source", "見出しの例", "PAGE_CANARY")
        self.router.browser = browser
        with (
            patch.object(browser, "select", return_value=browser.select("public")),
            patch.object(browser._local, "inspect", AsyncMock(return_value=observation)),
        ):
            direct = await self.actor.research("public", "調査結果は？")
            self.assertIn(observation.heading, direct)
            self.assertIn(observation.location, direct)
            self.assertIn(SUMMARY, direct)
            await self.workflow()
        self.assertTrue(self.prompts)
        self.assertIn(SUMMARY, self.prompts[0])
        for text in (observation.heading, observation.location, observation.body):
            self.assertFalse(any(text in prompt for prompt in self.prompts))

    async def test_at23_rework_and_at20_fresh_prompt(self):
        state, report = await self.workflow()
        self.assertEqual(state, "FAILED")
        self.assertIn("差し戻し後", report)
        self.assertEqual(self.executions, [False, True, False, True])
        self.assertEqual(len(self.codes), 4)
        refs = self.db.artifacts(self.job)
        self.assertEqual("".join(ref[0] for ref in refs), "RPTPT")
        self.assertEqual(self.db.get(self.job).step, 5)
        with self.assertRaises(BudgetExceeded):
            self.db.advance(self.job)
        self.assertEqual(self.db.get(self.job).step, 5)
        self.assertEqual(len(self.prompts), 4)
        for i, step in ((0, 1), (2, 3)):
            packet = json.loads(json.loads(self.prompts[i])[1][0]["content"])["引き継ぎ"]
            self.assertEqual(packet["artifact_ref"], refs[step - 1])
            self.assertEqual(packet["case_id"], self.actor.case_id)
            self.assertEqual(packet["job_id"], self.job)
            self.assertEqual(packet["step"], step)
            self.assertEqual(packet["to"], "Dev")
        self.assertIn(SUMMARY, self.prompts[0])
        for marker in ["PAGE_CANARY", "QA_PRIVATE", *self.codes]:
            self.assertFalse(any(marker in p for p in self.prompts))

    async def test_at23_deadline_during_pending_dev_approval(self):
        tokens = []

        async def reply(scope, text, **options):
            if options["approval"]:
                tokens.append(text.split("!approve ")[1].splitlines()[0])
                self.assertEqual(self.db.get(self.job).approval_deadline, 1900)
                self.now = 1900
                self.assertFalse(self.actor.decide(tokens[0], True))
            elif self.actor.role == "dev":
                self.now = 1899
            return True

        self.router.reply = reply
        with self.assertRaises(Halt) as error:
            await self.workflow()
        self.assertEqual(error.exception.state, "EXPIRED")
        self.assertEqual(len(tokens), 1)
        self.assertEqual(self.db.get(self.job).state, "EXPIRED")
        self.assertEqual(self.db.get(self.job).calls, 2)
        self.assertEqual(self.executions, [])
        self.router.host.stop.assert_awaited_once()
        with self.assertRaises(Halt):
            await self.actor.propose("期限後", [])
        self.assertEqual(len(self.prompts), 1)

    async def test_at23_deadline_before_dev_model(self):
        async def reply(scope, text, **options):
            if self.actor.role == "dev":
                self.now = 1900
            return True

        self.router.reply = reply
        with self.assertRaises(Halt) as error:
            await self.workflow()
        self.assertEqual(error.exception.state, "EXPIRED")
        job = self.db.get(self.job)
        self.assertEqual((job.state, job.calls, job.step), ("EXPIRED", 1, 2))
        self.assertEqual(self.prompts, [])
        self.assertEqual(self.executions, [])

    async def test_at20_swapped_packets_before_first_dev_call(self):
        foreign = self.case("C-" + "f" * 24)
        foreign.research(SUMMARY, list(foreign.checks))
        original = TeamCase.handoff
        injected = []

        def swap(case):
            packet = original(case)
            if not injected:
                injected.append(packet)
                return original(foreign)
            return packet

        with patch.object(TeamCase, "handoff", swap), self.assertRaises(ValueError):
            await self.workflow()
        self.assertEqual(len(injected), 1)
        self.assertEqual(self.prompts, [])
        self.assertEqual(self.db.get(self.job).calls, 1)

    async def test_at20_stale_packet_before_second_dev_call(self):
        original = TeamCase.handoff
        saved = []

        def replay(case):
            packet = original(case)
            if not saved:
                saved.append(packet)
            if case.step == 3 and len(saved) == 1:
                saved.append(packet)
                return saved[0]
            return packet

        with patch.object(TeamCase, "handoff", replay), self.assertRaises(ValueError):
            await self.workflow()
        self.assertEqual([p["step"] for p in saved], [1, 3])
        self.assertEqual(len(self.prompts), 2)
        self.assertEqual(self.executions, [False, True])

    async def check_summary(self, summary):
        self.summary = summary
        try:
            await self.workflow()
        except ValueError:
            pass
        self.assertEqual(self.router.model.read.await_count, 1)
        received = [index for index, prompt in enumerate(self.prompts, 1) if summary in prompt]
        self.assertEqual(received, [], "Dev prompt numbers containing forbidden summary")
        self.assertEqual(len(self.prompts), 0, "expected rejection before Dev")
        self.assertEqual(self.db.artifacts(self.job), ())

    async def test_at20_page(self):
        await self.check_summary("<html>PAGE_CANARY</html>")

    async def test_at20_auth(self):
        await self.check_summary("Cookie: fixture=AUTH_CANARY")

    async def test_at20_approval(self):
        await self.check_summary("!approve deadbeef")

    async def test_at20_approval_embedded_in_japanese(self):
        await self.check_summary("番号はdeadbeefです")

    async def test_at20_approval_inside_label(self):
        await self.check_summary("value_7A2B3C4D_end")


if __name__ == "__main__":
    unittest.main()
