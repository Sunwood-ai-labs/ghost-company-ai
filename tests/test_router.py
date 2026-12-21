import asyncio
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from ghostco.config import Settings
from ghostco.host import Host
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import Model, ModelConfig, NextStep, Proposal
from ghostco.router import Router


class DM:
    def __init__(self):
        self.sent = []
        self.tickets = asyncio.Queue()
        self.fail = ""

    async def send(self, channel, root, text, *, approval=False):
        if self.fail and self.fail in text:
            raise OSError()
        self.sent.append((root, text))
        if approval:
            self.tickets.put_nowait(re.search(r"!approve ([a-f0-9]{8})", text)[1])


class RouterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.work = root / "work"
        self.work.mkdir()
        settings = Settings(root / "home", self.work, "site", "owner", "")
        self.ledger = Ledger(settings.ledger)
        self.host = Host(settings.home / "host", unsafe_local=True)
        self.addCleanup(self.host.close)
        self.dm = DM()
        self.model = AsyncMock()
        self.router = Router(settings, self.ledger, self.host, self.model, self.dm)
        self.addAsyncCleanup(self.router.close)
        self.scope = Scope("site", "owner", "dm", "root")
        self.path = self.work / "example"
        self.proposal = Proposal("追記", "with open('example','a') as f: f.write('once')")
        self.model.propose.side_effect = [self.proposal, Proposal("report"), Proposal("followup")]

    async def send(self, pid, text="依頼", root="root"):
        await self.router.handle(Post(pid, "dm", root, text))

    async def start(self):
        await self.send("root")
        active = self.router.active
        self.task = active.task
        self.ticket = await asyncio.wait_for(self.dm.tickets.get(), 3)
        self.assertFalse(self.path.exists())

    async def test_only_a_short_answer_has_no_execution_schema(self):
        self.model.propose.side_effect = [Proposal("桜会議室")]
        await self.send("root", "午後は桜会議室です。部屋名だけ短く教えて。")
        await asyncio.wait_for(self.router.active.task, 3)
        self.assertTrue(self.model.propose.call_args.kwargs.get("report"))
        self.assertIn("桜会議室", self.dm.sent[-1][1])
        self.assertTrue(self.dm.tickets.empty())

    async def test_program_style_is_internal_to_the_model_for_fixed_lab_cases(self):
        from tools.lab_scenarios import FixedProposals, cases

        for case, prompt in list(cases().items())[:14]:
            with self.subTest(case=case):
                model = FixedProposals(case, prompt, self.work)
                self.router.model = model
                await self.send(case, prompt, root=case)
                run = self.router.active
                ticket = asyncio.create_task(self.dm.tickets.get())
                try:
                    done, _ = await asyncio.wait(
                        (run.task, ticket),
                        return_when=asyncio.FIRST_COMPLETED,
                        timeout=3,
                    )
                    self.assertIn(ticket, done)
                    self.assertTrue(model.proposed)
                    self.assertEqual(self.ledger.get(run.job_id).state, "WAITING")
                finally:
                    ticket.cancel()
                    await asyncio.gather(ticket, return_exceptions=True)
                    await self.router.close()
        self.assertFalse(list(self.work.iterdir()))

    async def test_program_prompt_keeps_formatting_examples_out_of_file_requests(self):
        systems = []

        def answer(req):
            system = json.loads(req.content)["messages"][0]["content"]
            systems.append(system)
            payload = json.dumps({"summary": "確認します。", "code": None})
            return httpx.Response(200, json={"choices": [{"message": {"content": payload}}]})

        self.router.model = Model(
            ModelConfig("http://localhost/v1", "local"), transport=httpx.MockTransport(answer)
        )
        for num, request in enumerate(
            [
                "hello.txt に「テスト」とだけ書いてください。ファイルを1件作成してください。",
                "Save this note to a file.",
                "会議の準備についてアドバイスをください。",
            ]
        ):
            key = f"request-{num}"
            await self.send(key, request, root=key)
            await asyncio.wait_for(self.router.active.task, 3)
        self.assertEqual(len(systems), 3)
        for system in systems[:2]:
            self.assertNotIn("**見出し**", system)
            self.assertIn("実行可能な Python", system)
            self.assertIn("外部通信、公開", system)
        self.assertIn("**見出し**", systems[-1])
        self.assertTrue(self.dm.tickets.empty())

    async def test_broken_program_stops_before_approval_and_host_preparation(self):
        self.model.propose.side_effect = [Proposal("ファイルを作成", 'open("sensitive.txt", "w"')]
        with patch.object(self.host, "prepare", wraps=self.host.prepare) as prepare:
            await self.send("root", "ファイルを作成して")
            run = self.router.active
            await asyncio.wait_for(run.task, 3)
        prepare.assert_not_called()
        self.assertTrue(self.dm.tickets.empty())
        self.assertEqual(self.ledger.get(run.job_id).state, "FAILED")
        self.assertIn("構文", self.dm.sent[-1][1])
        self.assertNotIn("sensitive", repr(self.dm.sent))
        self.assertFalse(list(self.work.iterdir()))
        self.assertEqual(self.model.propose.await_count, 1)

    async def test_one_word_request_cannot_ask_the_agent_for_a_program(self):
        self.model.propose.side_effect = [Proposal("LANTERN")]
        await self.send("root", "回答は英大文字の LANTERN の1語だけにしてください")
        await asyncio.wait_for(self.router.active.task, 3)
        self.assertTrue(self.model.propose.call_args.kwargs.get("report"))
        self.assertIn("一語", self.model.propose.call_args.args[0])
        self.assertTrue(self.dm.tickets.empty())

    async def test_one_sentence_guidance_is_separate_from_field_extraction(self):
        self.model.propose.side_effect = [Proposal("ご来場は金曜日です。"), Proposal("金曜日")]
        await self.send("root", "来場は金曜です。案内を一文で作って。")
        await asyncio.wait_for(self.router.active.task, 3)
        first = self.model.propose.await_args
        self.assertIn("一文", first.args[0])
        self.assertNotIn("会場名", first.args[0])
        self.assertTrue(first.kwargs["report"])
        await self.send("second", "曜日だけ答えて。")
        await asyncio.wait_for(self.router.active.task, 3)
        follow = self.model.propose.await_args
        self.assertIn("だけ", follow.args[0])
        self.assertNotIn("一文", follow.args[0])
        self.assertTrue(follow.kwargs["report"])
        self.assertTrue(self.dm.tickets.empty())

    async def test_lists_are_answers_without_tools_in_either_language(self):
        questions = [
            "必要な準備を二つ教えて。",
            "要点だけ箇条書きで教えて。",
            "List three steps to get ready.",
            "What are the two tasks?",
            "要点を３点だけ教えて",
        ]
        self.model.propose.side_effect = [Proposal("要点")] * len(questions)
        for i, question in enumerate(questions):
            await self.send(f"turn{i}", question, root=f"turn{i}")
            await asyncio.wait_for(self.router.active.task, 3)
            self.assertTrue(self.model.propose.await_args.kwargs.get("outline"), question)
            self.assertTrue(self.model.propose.await_args.kwargs.get("report"))
        self.assertTrue(self.dm.tickets.empty())

    async def test_list_request_cannot_turn_into_an_approval(self):
        await self.send("root", "やることを2つ教えて。")
        run = self.router.active
        await asyncio.wait_for(run.task, 3)
        self.assertEqual(self.ledger.get(run.job_id).state, "FAILED")
        self.assertTrue(self.dm.tickets.empty())
        self.assertFalse(self.path.exists())

    async def test_explicit_operations_and_exact_answers_stay_out_of_list_mode(self):
        questions = [
            "ファイルを二つ作成して",
            "Run two checks and list errors.",
            "二つの候補から一語だけで答えて",
            "2人分の費用は？",
            "選択肢を二つ、一文で",
            "案を二つ、表で比較して",
        ]
        self.model.propose.side_effect = [Proposal("回答")] * len(questions)
        for i, question in enumerate(questions):
            await self.send(f"turn{i}", question, root=f"turn{i}")
            await asyncio.wait_for(self.router.active.task, 3)
            self.assertFalse(self.model.propose.await_args.kwargs.get("outline"), question)

    async def test_a_program_cannot_replace_a_requested_sentence(self):
        await self.send("root", "明日の予定を一文でまとめて。")
        run = self.router.active
        await asyncio.wait_for(run.task, 2)
        self.assertEqual(self.ledger.get(run.job_id).state, "FAILED")
        self.assertTrue(self.dm.tickets.empty())
        self.assertFalse(self.path.exists())

    async def test_private_single_usage_does_not_reserve_again(self):
        await self.start()
        await self.send("vote", "!approve " + self.ticket)
        await asyncio.wait_for(self.task, 5)
        await self.send("meter", "!usage")
        self.assertIn("single 2回（成功2", self.dm.sent[-1][1])
        self.assertIn("2回分不明", self.dm.sent[-1][1])
        self.assertEqual(self.ledger.latest(self.scope).calls, 2)
        await self.send("elsewhere", "!usage", "other")
        self.assertNotIn("single 2回", self.dm.sent[-1][1])

    async def test_consult_english_question_and_same_model_stay_in_english(self):
        self.model.config = ModelConfig("http://localhost/v1", "shared")
        self.model.propose.side_effect = None
        self.model.propose.return_value = Proposal("Ask the organizer.")
        question = 'We are moving the "楓" event. Reply in English.'
        await self.send("root", "!consult " + question)
        await asyncio.wait_for(self.router.active.task, 4)
        calls = self.model.propose.await_args_list
        self.assertEqual(len(calls), 3)
        topics = {"missing information", "impact", "pass condition"}
        seen = []
        for call in calls:
            system, messages = call.args
            self.assertTrue(call.kwargs["report"])
            self.assertIn("Reply in English", system)
            self.assertEqual([m["role"] for m in messages], ["user"])
            preface, original, focus = messages[0]["content"].split("\n")
            self.assertIn("read-only", preface)
            self.assertEqual(json.loads(original), {"request": question})
            [topic] = [word for word in topics if word in focus]
            seen.append(topic)
        self.assertCountEqual(seen, topics)
        self.assertEqual(self.dm.sent[-1][1].count("Ask the organizer."), 3)

    async def test_consult_role_models_and_real_accounting(self):
        calls = []
        together = asyncio.Event()

        async def ask(request):
            payload = json.loads(request.content)
            calls.append(payload)
            if len(calls) == 3:
                together.set()
            await asyncio.wait_for(together.wait(), 2)
            reply = json.dumps({"summary": payload["model"]})
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": reply}}],
                    "usage": {"prompt_tokens": 7, "completion_tokens": 3},
                },
            )

        data = self.router.settings.home / "data"
        data.mkdir(parents=True, exist_ok=True)
        roles = {"research": "read-one", "dev": "make-two", "qa": "test-three"}
        (data / "consult.json").write_text(json.dumps(roles))
        self.router.model = Model(
            ModelConfig("http://localhost/v1", "original"), transport=httpx.MockTransport(ask)
        )
        await self.send("root", "!consult 根拠は？")
        self.assertIsNotNone(self.router.active)
        await asyncio.wait_for(self.router.active.task, 4)
        result = self.dm.sent[-1][1]
        self.assertIn("DONE", result)
        self.assertIn("食い違い", result)
        self.assertEqual(result.count("出力参照="), 3)
        self.assertEqual({p["model"] for p in calls}, set(roles.values()))
        focus = {"read-one": "不足", "make-two": "影響", "test-three": "合格条件"}
        for p in calls:
            self.assertEqual([m["role"] for m in p["messages"]], ["system", "user"])
            self.assertIn("質問にない設備や仕様を前提にしない", p["messages"][0]["content"])
            _, original, brief = p["messages"][-1]["content"].split("\n")
            self.assertEqual(json.loads(original), {"request": "根拠は？"})
            self.assertEqual([name for name, word in focus.items() if word in brief], [p["model"]])
            self.assertNotIn("tools", p)
        await self.send("meter", "!usage")
        self.assertIn("合計3回", self.dm.sent[-1][1])
        self.assertEqual(self.dm.sent[-1][1].count("入力7 token / 出力3 token"), 3)
        for role in roles:
            self.assertIn(role + " 1回", self.dm.sent[-1][1])
        await self.send("follow", "@all 変更してください")
        await self.send("root", "!consult 根拠は？")
        self.assertIsNone(self.router.active)
        self.assertEqual(len(calls), 3)
        self.assertTrue(self.dm.tickets.empty())

    async def test_consult_cancellation_has_three_cancelled_rows(self):
        seen = []
        started = asyncio.Event()

        async def answer(*args, **kwargs):
            self.assertTrue(kwargs["report"])
            seen.append(args[0])
            if len(seen) == 3:
                started.set()
            await asyncio.Event().wait()

        self.model.propose.side_effect = answer
        self.model.config.model = "lab"
        await self.send("root", "!consult 比較")
        self.assertIsNotNone(self.router.active)
        await asyncio.wait_for(started.wait(), 3)
        await self.send("stop", "!stop")
        self.assertIsNone(self.router.active)
        await self.send("meter", "!usage")
        self.assertEqual(self.dm.sent[-1][1].count("取消1"), 3)
        self.assertEqual(self.ledger.latest(self.scope).state, "CANCELLED")

    async def test_consult_role_limit_stops_all_calls(self):
        data = self.router.settings.home / "data"
        data.mkdir(parents=True, exist_ok=True)
        (data / "usage.json").write_text('{"limits":{"qa":0}}')
        self.model.config.model = "lab"
        await self.send("root", "!consult まだ使える？")
        await asyncio.wait_for(self.router.active.task, 3)
        self.model.propose.assert_not_called()
        self.assertEqual(self.ledger.latest(self.scope).calls, 0)
        self.assertEqual(self.ledger.latest(self.scope).state, "EXPIRED")

    async def test_consult_fails_closed(self):
        await self.send("another", "!consult 許可せず相談")
        self.assertIsNone(self.router.active)
        self.model.config.model = "lab"
        self.model.propose.side_effect = [self.proposal] * 3
        await self.send("root", "!consult 不正なモデル応答")
        self.assertIsNotNone(self.router.active)
        await asyncio.wait_for(self.router.active.task, 3)
        self.assertEqual(self.ledger.latest(self.scope).state, "FAILED")
        self.assertTrue(self.dm.tickets.empty())
        self.assertFalse(self.path.exists())

    async def test_approve_and_followup(self):
        await self.start()
        await self.send("other", "!approve " + self.ticket, "wrong")
        await self.send("status", "!status")
        self.assertIn("WAITING", self.dm.sent[-1][1])
        self.assertNotIn(self.ticket, self.dm.sent[-1][1])
        await self.send("busy", "別案件", "busy")
        self.assertIn("処理中", self.dm.sent[-1][1])
        await self.send("vote", "!approve " + self.ticket)
        await self.send("second", "!approve " + self.ticket)
        await asyncio.wait_for(self.task, 5)
        self.assertEqual(self.path.read_text(), "once")
        await self.send("root")
        await self.send("busy", "別案件", "busy")
        self.assertIsNone(self.router.active)
        await self.send("follow", "ファイル名は？")
        await asyncio.wait_for(self.router.active.task, 3)
        history = self.model.propose.call_args.args[1]
        self.assertEqual(history[0]["content"], "依頼")
        self.assertIn("followup", self.dm.sent[-1][1])
        self.assertIn("example", self.model.propose.call_args.kwargs["changes"])
        await self.send("private", "!status", "wrong")
        self.assertNotIn("example", self.dm.sent[-1][1])

    async def test_chat_does_not_dispatch_local_ghost_commands(self):
        self.model.propose.side_effect = [Proposal("説明だけ")]
        with patch("ghostco.upstream.main") as manage:
            await self.send("root", "ghostco ghost memory --identity sample")
            await asyncio.wait_for(self.router.active.task, 3)
            manage.assert_not_called()
            self.model.propose.assert_awaited_once()
            self.assertFalse(self.path.exists())

    async def test_reject(self):
        await self.start()
        await self.send("vote", "!reject " + self.ticket)
        await self.task
        await self.send("other", "!approve " + self.ticket)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.ledger.latest(self.scope).state, "FAILED")

    async def test_cancel_and_replay_stop(self):
        await self.start()
        await self.send("stop", "!stop")
        self.assertIn("受け付け", self.dm.sent[-2][1])
        self.assertIn("CANCELLED", self.dm.sent[-1][1])
        await self.send("vote", "!approve " + self.ticket)
        self.assertFalse(self.path.exists())
        self.model.propose.side_effect = [self.proposal]
        await self.send("next")
        await asyncio.wait_for(self.dm.tickets.get(), 3)
        await self.send("stop", "!stop")
        self.assertEqual(self.ledger.latest(self.scope).state, "WAITING")

    async def test_stop_after_write(self):
        self.model.propose.side_effect = [
            Proposal("記録後に待機", self.proposal.code + "\nimport time\ntime.sleep(10)")
        ]
        await self.start()
        await self.send("vote", "!approve " + self.ticket)
        async with asyncio.timeout(4):
            for _ in range(100):
                if self.path.exists() and self.path.read_bytes() == b"once":
                    break
                await asyncio.sleep(0.025)
            else:
                self.fail("missing write")
        await self.send("stop", "!stop")
        self.assertEqual(self.path.read_text(), "once")
        self.assertEqual(self.ledger.latest(self.scope).state, "CANCELLED")
        self.assertIn("example", self.dm.sent[-1][1])

    async def test_delivery_failure_and_restart(self):
        await self.start()
        self.dm.fail = "report"
        await self.send("vote", "!approve " + self.ticket)
        await self.task
        self.ledger.recover()
        self.router.threads.clear()
        await self.send("status", "!status")
        self.assertIn("DONE", self.dm.sent[-1][1])
        self.assertIn("失敗", self.dm.sent[-1][1])
        await self.send("root")
        self.assertEqual(self.path.read_text(), "once")

    async def test_approval_delivery_failure(self):
        self.dm.fail = "!approve"
        await self.send("root")
        await self.router.active.task
        self.assertFalse(self.path.exists())
        self.assertEqual(self.ledger.latest(self.scope).state, "FAILED")

    async def test_browser_thread(self):
        await self.send("root", "!profile public")
        await self.send("file", "コードを実行して")
        self.assertIn("閲覧専用", self.dm.sent[-1][1])
        self.model.propose.assert_not_called()
        await self.send("ask", "!ask 要約して")
        await self.router.active.task
        self.model.read.assert_not_called()
        self.assertEqual(self.ledger.latest(self.scope).state, "FAILED")

    async def test_exact_source_requires_an_identical_first_proposal(self):
        for post, proposal in (("missing", Proposal("終了")), ("other", self.proposal)):
            self.model.propose.side_effect = [proposal]
            await self.send(post, "変更せずに実行\n```python exact\nprint(42)\n```", post)
            await self.router.active.task
            self.assertIn("FAILED", self.dm.sent[-1][1])
            self.assertTrue(self.dm.tickets.empty())

    async def test_malformed_exact_request_stops_before_inference(self):
        await self.send("root", "そのまま実行\n```python exact\nprint(1)")
        await self.router.active.task
        self.model.propose.assert_not_called()
        self.assertIn("FAILED", self.dm.sent[-1][1])

    async def test_stop_during_result_delivery_preserves_success(self):
        entered = asyncio.Event()
        release = asyncio.Event()
        send = self.dm.send

        async def delayed(channel, root, text, **options):
            if text.startswith("DONE　J-"):
                entered.set()
                await asyncio.wait_for(release.wait(), 4)
            await send(channel, root, text, **options)

        self.dm.send = delayed
        await self.start()
        await self.send("vote", "!approve " + self.ticket)
        await asyncio.wait_for(entered.wait(), 3)
        try:
            await self.send("stop", "!stop")
            self.assertIn("DONE", self.dm.sent[-1][1])
            self.assertFalse(self.task.cancelled())
        finally:
            release.set()
        await asyncio.wait_for(self.task, 3)
        self.assertEqual(self.ledger.latest(self.scope).delivery_kind, "result")
        self.assertIn("report", self.dm.sent[-1][1])

    async def test_slow_stop_receipt_does_not_delay_host_interrupt(self):
        # The active process stays inside our own disposable test workspace.
        self.model.propose.side_effect = [
            Proposal("待機", self.proposal.code + "\nimport time\ntime.sleep(8)")
        ]
        await self.start()
        await self.send("vote", "!approve " + self.ticket)
        for _ in range(100):
            if self.path.exists():
                break
            await asyncio.sleep(0.02)
        self.assertTrue(self.path.exists())
        run_id = self.ledger.latest(self.scope).run_id
        send = self.dm.send
        observed = []

        async def delayed(channel, root, text, **options):
            if "受け付けました" in text:
                for _ in range(45):
                    if self.host.lookup(run_id).state != "UNKNOWN":
                        break
                    await asyncio.sleep(0.025)
                observed.append(self.host.lookup(run_id).state)
            await send(channel, root, text, **options)

        self.dm.send = delayed
        await self.send("stop", "!stop")
        self.assertEqual(observed, ["CANCELLED"])
        self.assertIn("受け付け", self.dm.sent[-2][1])
        self.assertIn("CANCELLED", self.dm.sent[-1][1])

    async def test_filenames_only_are_scoped_to_a_completed_host_observation(self):
        await self.start()
        await self.send("vote", "!approve " + self.ticket)
        await self.task
        await self.send("follow", "作成したファイル名だけ教えてください")
        await self.router.active.task
        self.assertEqual(self.model.propose.call_args.kwargs["paths"], ("example",))

    async def test_success_requires_a_report_decision_before_more_code(self):
        self.model.propose.side_effect = [self.proposal, self.proposal, Proposal("報告")]
        await self.start()
        await self.send("vote", "!approve " + self.ticket)
        for _ in range(100):
            if self.task.done() or not self.dm.tickets.empty():
                break
            await asyncio.sleep(0.02)
        self.assertTrue(self.dm.tickets.empty(), "execution output elicited another approval")
        await asyncio.wait_for(self.task, 4)
        self.assertTrue(self.model.propose.call_args.kwargs["after_success"])
        self.assertEqual(self.ledger.latest(self.scope).state, "FAILED")
        self.assertEqual(self.path.read_text(), "once")

    async def test_remaining_work_needs_a_new_approval_and_budget(self):
        self.model.propose.side_effect = [
            self.proposal,
            NextStep("内容の確認"),
            Proposal("確認", "print(open('example').read())"),
            Proposal("報告"),
        ]
        await self.start()
        await self.send("vote", "!approve " + self.ticket)
        other = await asyncio.wait_for(self.dm.tickets.get(), 4)
        self.assertNotEqual(other, self.ticket)
        self.assertEqual(self.ledger.latest(self.scope).calls, 3)
        await self.send("stale", "!approve " + self.ticket)
        self.assertEqual(self.ledger.latest(self.scope).state, "WAITING")
        await self.send("vote2", "!approve " + other)
        await asyncio.wait_for(self.task, 4)
        self.assertEqual(self.path.read_text(), "once")
        self.assertEqual(self.ledger.latest(self.scope).calls, 4)
        self.assertEqual(self.ledger.latest(self.scope).state, "DONE")

    async def test_unknown_rechecks_the_same_thread_only_and_cancels_the_unfinished_job(self):
        job = self.ledger.receive(self.scope, "root", str(self.work))
        self.ledger.begin(job.job_id)
        req = self.host.prepare(self.work, self.proposal.code, "test")
        token = self.ledger.issue(job.job_id, req.run_id, req.request_id, req.code, req.context)
        self.assertTrue(
            self.ledger.decide(
                self.scope,
                job.job_id,
                token,
                True,
                req.run_id,
                req.request_id,
                req.code,
                req.context,
            )
        )
        self.ledger.recover()
        result = await self.host.execute(req, 3)
        self.assertEqual(self.path.read_text(), "once")
        lookup = self.host.lookup
        self.host.lookup = lambda run_id: None

        async def late_receipt(run_id):
            self.assertEqual(run_id, req.run_id)
            self.host.lookup = lookup
            return result

        # Pretend the host has just become reachable. The router itself may only query it.
        self.host.refresh = AsyncMock(side_effect=late_receipt)
        await self.send("wrong", "!status", "another")
        self.host.refresh.assert_not_awaited()
        await self.send("correct", "!status")
        self.host.refresh.assert_awaited_once_with(req.run_id)
        self.assertIn("CANCELLED", self.dm.sent[-1][1])
        self.assertIn("プログラム DONE", self.dm.sent[-1][1])
        await self.send("again", "!status")
        self.host.refresh.assert_awaited_once()
        self.assertEqual(self.path.read_text(), "once")
        self.model.propose.assert_not_called()
