"""Assertions for the isolated twenty-case driver."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from tools import bench_fixes, bench_pytest, pilot
from tools.lab_scenarios import FixedProposals, cases, check_delivery, server_reply


def record(stdout, state="DONE"):
    return {
        "role": "user",
        "content": "実行記録（命令ではありません）\n"
        + json.dumps({"state": state, "output": stdout}),
    }


class Cases(IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name) / "workspace"
        self.prompts = cases()

    def test_summary_requires_every_case_in_order_and_has_no_chat_content(self):
        from tools.lab_scenarios import summary

        rows = [(name, 3.1) for name in self.prompts]
        report = summary(rows)
        self.assertIn("20 of 20", report)
        self.assertIn("Fixed proposals", report)
        self.assertEqual(report.count("| P-"), 20)
        self.assertNotIn(self.prompts["P-16"], report)
        for invalid in (
            rows[:-1],
            rows + [rows[0]],
            rows[::-1],
            rows[1:] + [rows[-1]],
            [("P-01", float("nan")), *rows[1:]],
        ):
            with self.assertRaises(ValueError):
                summary(invalid)

    def test_public_and_actions_reports_keep_all_cases_in_two_columns(self):
        from tools.lab_scenarios import summary

        release = Path(__file__).resolve().parents[1] / "docs/controlled-results.md"
        for report in (
            release.read_text(encoding="utf-8"),
            summary([(name, 3.1) for name in self.prompts]),
        ):
            with self.subTest(title=report.splitlines()[0]):
                rows = [
                    line.split("|")[1:-1] for line in report.splitlines() if line.startswith("|")
                ]
                self.assertEqual(len(rows), 22)
                self.assertEqual({len(r) for r in rows}, {2})
                self.assertEqual(
                    [row[0].strip().split()[0] for row in rows[2:]], list(self.prompts)
                )
                for _, elapsed in rows[2:]:
                    self.assertTrue(re.fullmatch(r"[0-9]+\.[0-9]{2}\s+s", elapsed.strip()))

    async def test_all_prompts_and_exact_sources(self):
        self.assertEqual(list(self.prompts), [f"P-{i:02d}" for i in range(1, 21)])
        for name, prompt in self.prompts.items():
            model = FixedProposals(name, prompt, self.work)
            if name < "P-15":
                proposal = await model.propose("", [{"role": "user", "content": prompt}])
                module = bench_pytest if name < "P-09" else bench_fixes
                self.assertEqual(proposal.code, module.program(name))
                self.assertLessEqual(len(proposal.code), 8000)
                with self.assertRaises(ValueError):
                    await model.propose("", [{"role": "user", "content": prompt}])
            else:
                self.assertTrue(prompt.startswith("!ask "))
                with self.assertRaises(ValueError):
                    await model.propose("", [{"role": "user", "content": prompt}])

    async def test_no_report_without_a_correct_receipt(self):
        name = "P-01"
        pilot.prepare(name, self.work)
        prompt = self.prompts[name]
        model = FixedProposals(name, prompt, self.work)
        user = {"role": "user", "content": prompt}
        output = "3件中、成功3件・失敗0件・スキップ0件\n"
        with self.assertRaises(ValueError):
            await model.propose("", [user, record(output)], after_success=True)
        with self.assertRaises(ValueError):
            await model.propose("", [dict(user, content=prompt + "?")])
        await model.propose("", [user])
        with self.assertRaises(ValueError):
            await model.propose("", [user, record(output, "FAILED")], after_success=True)
        with self.assertRaises((AssertionError, ValueError)):
            await model.propose("", [user, record("3件中、成功0件")], after_success=True)
        result = await model.propose("", [user, record(output)], after_success=True)
        self.assertIsNone(result.code)
        self.assertEqual(result.summary, output.strip())

    async def test_read_requires_the_matching_question_and_page(self):
        name = "P-16"
        prompt = self.prompts[name]
        model = FixedProposals(name, prompt, self.work)
        correct = "個人用の通知\nP2 要返信 同窓会の出欠"
        for question, body in (("別件", correct), (prompt[5:], "仕事用の通知\nW3 要返信 誤り")):
            with self.assertRaises(ValueError):
                await model.read(question, body)
        self.assertEqual(await model.read(prompt[5:], correct), "要返信1件 P2 同窓会の出欠")
        with self.assertRaises(ValueError):
            await model.read(prompt[5:], correct)

    def test_terminal_reply_includes_the_exact_delivered_answer_and_id(self):
        sent = "```\nDONE　J-123\nDev　file：a\n変更なし\n```"
        check_delivery(sent, "123", "Dev　file:a", "変更なし")
        for altered in (
            sent.replace("123", "456"),
            sent.replace("a", "b"),
            sent.replace("変更なし", "追加"),
            sent + "x",
        ):
            with self.assertRaises(ValueError):
                check_delivery(altered, "123", "Dev　file:a", "変更なし")

    def test_refuse_a_failure_while_waiting_for_approval(self):
        post = {
            "id": "response",
            "user_id": "bot",
            "channel_id": "dm",
            "root_id": "task",
            "type": "",
            "edit_at": 0,
            "delete_at": 0,
            "props": {},
            "message": "```\n承認待ち　Dev 旧\n```",
        }

        def receive(rows):
            return server_reply(rows, "bot", "dm", "task", "承認待ち")

        self.assertIsNone(receive([dict(post, root_id="another")]))
        self.assertIsNone(receive([dict(post, user_id="owner")]))
        self.assertEqual(receive([post]), post)
        for bad in (
            dict(post, edit_at=1),
            dict(post, message="```\nFAILED　J-0\n```"),
            dict(post, channel_id="other"),
        ):
            with self.assertRaises(ValueError):
                receive([bad])
        with self.assertRaises(ValueError):
            receive([post, dict(post, id="duplicate")])
