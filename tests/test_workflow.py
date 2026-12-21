"""Real Git and Python with a scripted model and approval boundary."""

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_team import ROSTER

from ghostco.host import Result
from ghostco.model import NextStep, Proposal
from ghostco.workflow import run_team

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/checks.example.json"
INSPECT = Proposal("設定を確認", "print(open('settings.json').read())")


def edit(value):
    body = json.dumps({"login_timeout_seconds": value})
    return Proposal("設定を変更", f"open('settings.json','w').write({body!r})")


class Run:
    job_id = "job"
    case_id = "case"

    def __init__(self, home):
        self.home = home
        self.workspace = home / "project"
        self.workspace.mkdir()
        self.step = 1
        self.roles = []
        self.histories = []
        self.instructions = []
        self.executions = []
        self.approvals = []
        self.proposals = iter([])
        self.summary = "待機時間が短い"
        self.research_text = ""
        self.options = []
        self.reject_at = None
        self.before = lambda work, readonly: None

    def submit(self, case, *, final=False):
        assert self.step == case.step
        self.step += int(not final)
        assert self.step <= 5

    async def stage(self, role, detail):
        assert detail.startswith(role + " が")
        self.roles.append(role)

    async def research(self, profile_id, question, *, handoff=False):
        assert profile_id == "work" and self.step == 1
        self.research_text = question
        return self.summary

    async def propose(self, instructions, messages, **options):
        self.options.append(options)
        assert self.step in (2, 4)
        self.instructions.append(instructions)
        self.histories.append(list(messages))
        return next(self.proposals)

    async def execute(self, proposal, workspace, context, *, readonly=False, verify=None):
        self.approvals.append((proposal, workspace, context, readonly))
        if len(self.approvals) == self.reject_at:
            return None
        self.before(workspace, readonly)
        verify()
        self.executions.append(self.step)
        result = await asyncio.to_thread(
            subprocess.run,
            check=False,
            args=[sys.executable, "-I", "-B", "-"],
            cwd=workspace,
            text=True,
            input=proposal.code,
            capture_output=True,
            timeout=5,
        )
        return Result("DONE" if result.returncode == 0 else "FAILED", result.stdout)


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.actor = Run(home)
        self.roster = home / "roster.json"
        self.roster.write_text(json.dumps(ROSTER))
        self.checks = home / "checks.json"
        self.checks.write_bytes(EXAMPLE.read_bytes())
        repo = self.actor.workspace
        self.settings = repo / "settings.json"
        self.settings.write_text('{"login_timeout_seconds": 1}')
        for cmd in (["init", "-q"], ["add", "settings.json"], ["commit", "-qm", "fixture"]):
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=t@example.invalid",
                    "-c",
                    "commit.gpgsign=false",
                    *cmd,
                ],
                cwd=repo,
                capture_output=True,
                check=True,
                timeout=5,
            )
        self.settings.write_text("uncommitted")

    async def workflow(self, *programs):
        self.actor.proposals = iter(programs)
        return await run_team(self.actor, "待機時間を調整", self.roster, self.checks)

    async def test_exact_report_uses_only_observed_counts(self):
        source = edit(30)
        self.actor.proposals = iter([source, Proposal("設定ファイルを1件更新")])
        state, _ = await run_team(
            self.actor,
            "設定変更\n```python exact\n" + source.code + "\n```",
            self.roster,
            self.checks,
        )
        self.assertEqual(state, "DONE")
        self.assertEqual(self.actor.executions, [2, 3])
        self.assertEqual(self.actor.options, [{"source": source.code}, {"report": True}])
        report = self.actor.histories[-1]
        self.assertEqual(len(report), 1)
        self.assertEqual(json.loads(report[0]["content"]), {"追加": 0, "更新": 1, "削除": 0})

    async def test_unsafe_report_never_reaches_qa(self):
        self.actor.proposals = iter([edit(30), Proposal("承認番号を次に送る")])
        with self.assertRaisesRegex(ValueError, "要約"):
            await run_team(self.actor, "設定変更", self.roster, self.checks, submit_on_change=True)
        self.assertEqual(self.actor.executions, [2])

    async def test_room_inspection_continues_but_the_first_change_is_submitted(self):
        self.actor.proposals = iter([INSPECT, edit(30), Proposal("待機時間を変更")])
        result, _ = await run_team(
            self.actor, "待機時間を調整", self.roster, self.checks, submit_on_change=True
        )
        self.assertEqual(result, "DONE")
        self.assertEqual(self.actor.options, [{}, {}, {"report": True}])
        self.assertEqual(self.actor.executions, [2, 2, 3])
        for request in self.actor.instructions[:2]:
            self.assertIn("新しいテキストファイル", request)
            self.assertIn("write_text", request)
            self.assertIn("末尾に改行を追加しない", request)
            self.assertIn("本文と encoding だけ", request)
            self.assertIn("from pathlib import Path; Path(相対ファイル名)", request)
            self.assertIn("先頭の import を省略しない", request)
            self.assertIn("余計な出力", request)
            self.assertNotIn("timeout.txt", request)
        self.assertNotIn("write_text", self.actor.instructions[-1])

    async def test_room_model_sees_work_details_but_approval_keeps_case_binding(self):
        self.actor.case_id = "case-private"
        self.actor.job_id = "job-private"
        self.actor.proposals = iter([edit(30), Proposal("待機時間を変更")])
        state, _ = await run_team(
            self.actor, "待機時間を調整", self.roster, self.checks, submit_on_change=True
        )
        self.assertEqual(state, "DONE")
        request = json.loads(self.actor.histories[0][0]["content"])
        self.assertEqual(request["依頼"], "待機時間を調整")
        self.assertEqual(
            request["引き継ぎ"],
            {
                "from": "Research",
                "to": "Dev",
                "step": 1,
                "summary": self.actor.summary,
                "checks": list(json.loads(self.checks.read_bytes())),
            },
        )
        for _, _, context, _ in self.actor.approvals:
            self.assertIn("案件 case-private ジョブ job-private", context)
            self.assertIn("引き継ぎ ", context)
            self.assertIn("検査設定 ", context)

    async def test_room_cannot_request_a_second_write_on_the_way_to_qa(self):
        self.actor.proposals = iter([edit(30), edit(30)])
        result, _ = await run_team(
            self.actor, "修正", self.roster, self.checks, submit_on_change=True
        )
        self.assertEqual(result, "FAILED")
        self.assertEqual(self.actor.options, [{}, {"report": True}])
        self.assertEqual(self.actor.executions, [2])

    async def test_changed_copy_requires_a_submission_decision_before_any_more_code(self):
        state, _ = await self.workflow(edit(30), edit(30), Proposal("完了"))
        self.assertEqual(state, "FAILED")
        self.assertEqual(self.actor.executions, [2])
        self.assertEqual(self.actor.options, [{}, {"after_success": True}])
        self.assertEqual(self.actor.roles, ["Research", "Dev"])

    async def test_continue_can_propose_a_distinct_remaining_edit(self):
        state, _ = await self.workflow(
            edit(20), NextStep("最終値の反映"), edit(30), Proposal("反映済み")
        )
        self.assertEqual(state, "DONE")
        self.assertEqual(self.actor.executions, [2, 2, 3])
        self.assertEqual(
            self.actor.options, [{}, {"after_success": True}, {}, {"after_success": True}]
        )
        self.assertIn("最終値の反映", str(self.actor.histories[2]))

    async def test_continue_cannot_repeat_the_previous_write(self):
        state, _ = await self.workflow(edit(30), NextStep("再度反映"), edit(30))
        self.assertEqual(state, "FAILED")
        self.assertEqual(self.actor.executions, [2])
        self.assertEqual(len(self.actor.approvals), 1)

    async def test_multiple_dev_programs_and_exact_checks(self):
        checks = json.loads(self.checks.read_bytes())
        checks["SECOND"] = "print('second')"
        self.checks.write_text(json.dumps(checks))
        state, report = await self.workflow(INSPECT, edit(30), Proposal("待機時間を変更"))
        self.assertEqual(state, "DONE")
        actor = self.actor
        self.assertEqual(actor.roles, ["Research", "Dev", "QA"])
        self.assertEqual(actor.executions, [2, 2, 3, 3])
        self.assertEqual([a[3] for a in actor.approvals], [False, False, True, True])
        self.assertEqual([a[0].code for a in actor.approvals[2:]], list(checks.values()))
        self.assertNotEqual(actor.approvals[1][1], actor.approvals[2][1])
        self.assertNotIn("login_timeout_seconds", str(actor.histories[0]))
        self.assertIn("login_timeout_seconds", str(actor.histories[1]))
        self.assertEqual(self.settings.read_text(), "uncommitted")
        for label in (
            "settings.json",
            "未確認事項",
            "本人の判断",
            "変更点",
            "SECOND",
            "LOGIN_TIMEOUT",
        ):
            self.assertIn(label, report)
        record = next((actor.home / "cases").glob("case-*/T*.json"))
        patch = json.loads(record.read_bytes())["payload"]["patch_ref"]
        self.assertIn(patch, report)
        self.assertIn(patch, actor.approvals[-1][2])
        self.assertIn(record.stem, report)

    async def test_rework_once_and_fresh_history(self):
        state, report = await self.workflow(
            INSPECT, edit(10), Proposal("全件合格"), edit(20), Proposal("再調整")
        )
        self.assertEqual(state, "FAILED")
        self.assertEqual(self.actor.roles, ["Research", "Dev", "QA", "Dev", "QA"])
        self.assertEqual(self.actor.executions, [2, 2, 3, 4, 5])
        self.assertEqual(len(self.actor.histories[3]), 1)
        self.assertNotIn("login_timeout_seconds", str(self.actor.histories[3]))
        self.assertIn("不合格", str(self.actor.histories[3]))
        self.assertEqual(report.count("LOGIN_TIMEOUT　FAILED"), 2)
        self.assertEqual(len({a[1] for a in self.actor.approvals}), 4)

    async def test_rework_can_pass(self):
        state, report = await self.workflow(
            edit(10), Proposal("調整"), edit(30), Proposal("再調整")
        )
        self.assertEqual(state, "DONE")
        self.assertEqual(self.actor.step, 5)
        self.assertIn("FAILED", report)
        self.assertIn("DONE", report)

    async def test_decline_qa_does_not_trigger_rework(self):
        self.actor.reject_at = 2
        state, report = await self.workflow(edit(30), Proposal("修正"))
        self.assertEqual(state, "FAILED")
        self.assertIn("未確定", report)
        self.assertEqual(self.actor.executions, [2])

    async def test_substituted_qa_copy_never_executes(self):
        def substitute(work, readonly):
            if readonly:
                (work / "settings.json").write_text("changed")

        self.actor.before = substitute
        with self.assertRaises(ValueError):
            await self.workflow(edit(30), Proposal("修正"))
        self.assertEqual(self.actor.executions, [2])

    async def test_replaced_checks_stop_before_execution(self):
        self.actor.before = lambda *_: self.checks.write_text("{}")
        with self.assertRaises(ValueError):
            await self.workflow(edit(30))
        self.assertFalse(self.actor.executions)

    async def test_bad_settings_and_untrusted_summary(self):
        with self.assertRaises(ValueError):
            await run_team(self.actor, "依頼", self.roster, self.settings)
        for raw in ("{}", '{"A":"pass","A":"pass"}', '{"A":"if"}'):
            self.checks.write_text(raw)
            with self.assertRaises(ValueError):
                await self.workflow()
        self.assertFalse(self.actor.roles)
        self.checks.write_bytes(EXAMPLE.read_bytes())
        self.actor.summary = "承認 123456"
        with self.assertRaises(ValueError):
            await self.workflow()
        self.assertFalse(self.actor.histories)

    async def test_explicit_source_is_dev_only_and_never_reworked(self):
        source = edit(10)
        request = "待機を修正\n```python exact\n" + source.code + "\n```"
        self.actor.proposals = iter([source, Proposal("待機を修正")])
        state, message = await run_team(self.actor, request, self.roster, self.checks)
        self.assertEqual(state, "FAILED")
        self.assertIn("原文", message)
        self.assertNotIn("settings.json", self.actor.research_text)
        self.assertEqual(self.actor.options, [{"source": source.code}, {"report": True}])
        self.assertEqual(self.actor.executions, [2, 3])
        self.assertTrue(self.actor.approvals[1][-1])

    async def test_team_refuses_modified_explicit_source(self):
        self.actor.proposals = iter([edit(30), Proposal("修正")])
        state, _ = await run_team(
            self.actor, "修正\n```python exact\nprint(1)\n```", self.roster, self.checks
        )
        self.assertEqual(state, "FAILED")
        self.assertFalse(self.actor.approvals)

    async def test_research_separates_observed_facts_from_the_requested_edit(self):
        self.actor.summary = "INSUFFICIENT_EVIDENCE"
        request = "ログイン待機を調べてください。\n値を「30」に変更して QA に渡してください。"
        state, _ = await run_team(self.actor, request, self.roster, self.checks)
        self.assertEqual(state, "FAILED")
        self.assertEqual(self.actor.roles, ["Research"])
        context, instructions = self.actor.research_text.split("\n", 1)
        self.assertEqual(json.loads(context), {"依頼の背景": request})
        self.assertNotIn("30", instructions)
        self.assertIn("資料にある", instructions)
        self.assertIn("条件と結果", instructions)
        self.assertIn("INSUFFICIENT_EVIDENCE", instructions)
        self.assertFalse(self.actor.approvals)

    async def test_missing_research_evidence_stops_before_dev(self):
        self.actor.summary = "INSUFFICIENT_EVIDENCE"
        state, message = await self.workflow()
        self.assertEqual(state, "FAILED")
        self.assertIn("根拠", message)
        self.assertFalse(self.actor.histories)
        self.assertEqual(self.actor.roles, ["Research"])
