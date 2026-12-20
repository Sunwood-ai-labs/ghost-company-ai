"""Assertions for the isolated twenty-case driver."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from tools import bench_fixes, bench_pytest, pilot
from tools.lab_scenarios import FixedProposals, cases, check_delivery, result_body, server_reply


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
        sent = "DONE　J-123\nDev　file:a\n変更なし"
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
            "props": {"ghostco_kind": "approval", "ghostco_reader": "owner"},
            "message": "承認待ち　Dev 実行確認",
        }

        def receive(rows):
            return server_reply(rows, "bot", "dm", "task", "承認待ち", owner="owner")

        self.assertIsNone(receive([dict(post, root_id="another")]))
        self.assertIsNone(receive([dict(post, user_id="owner")]))
        self.assertEqual(receive([post]), post)
        for bad in (
            dict(post, edit_at=1),
            dict(
                post,
                message="作業に失敗しました。",
                props={"ghostco_kind": "result", "ghostco_reader": "owner"},
            ),
            dict(post, message="```承認待ち```"),
            dict(post, channel_id="other"),
        ):
            with self.assertRaises(ValueError):
                receive([bad])
        with self.assertRaises(ValueError):
            receive([post, dict(post, id="duplicate")])

    async def test_only_ask_accepts_an_owner_answer(self):
        mm = SimpleNamespace(bot="bot", owner="owner", dm="dm")
        props = {"ghostco_kind": "answer", "ghostco_reader": mm.owner}
        post = {
            "user_id": mm.bot,
            "channel_id": mm.dm,
            "root_id": "task",
            "type": "",
            "delete_at": 0,
            "edit_at": 0,
            "props": props,
            "message": "要返信1件",
        }

        def receive(row):
            return server_reply(
                [row], mm.bot, mm.dm, "task", None, owner=mm.owner, plain="要返信1件"
            )

        self.assertEqual(receive(post), post)
        self.assertEqual(await result_body(mm, post, "!ask 通知", "123"), "要返信1件")
        for bad in (
            {},
            dict(props, ghostco_reader="other"),
            dict(props, ghostco_drive="[]"),
            dict(props, ghostco_kind="result"),
        ):
            with self.assertRaises(ValueError):
                receive(dict(post, props=bad))
        with self.assertRaises(ValueError):
            await result_body(mm, post, "!check", "123")

    async def test_check_reads_exact_private_result(self):
        mm = SimpleNamespace(bot="bot", owner="owner", dm="dm")
        post = {
            "user_id": mm.bot,
            "channel_id": mm.dm,
            "root_id": "task",
            "type": "",
            "delete_at": 0,
            "edit_at": 0,
            "message": "作業が完了しました。",
            "props": {
                "ghostco_kind": "result",
                "ghostco_reader": mm.owner,
                "ghostco_drive": "refs",
            },
        }
        raw = "DONE　J-123\n登録ページを確認しました。"
        with patch("tools.lab_scenarios.record", new_callable=AsyncMock) as read:
            read.return_value = raw
            self.assertEqual(await result_body(mm, post, "!check", "123"), raw)
            read.assert_awaited_once_with(mm, post)
            for altered in (raw.replace("123", "456"), raw + "x", post["message"]):
                read.return_value = altered
                with self.assertRaises(ValueError):
                    await result_body(mm, post, "!check", "123")
