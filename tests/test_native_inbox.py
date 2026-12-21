import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ghostco.config import Settings
from ghostco.host import Host
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import ModelConfig, Proposal
from ghostco.office import Office
from ghostco.router import Router

DM, ROOM, TOPIC = (char * 26 for char in "dct")


class NativeInboxTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.work = base / "work"
        self.work.mkdir()
        self.settings = Settings(base / "home", self.work, "site", "owner", "")
        self.runtime = self.settings.home / "native" / "runtime"
        self.runtime.mkdir(parents=True)
        self.db = Ledger(self.settings.ledger)
        host = Host(self.settings.home / "host", unsafe_local=True)
        self.addCleanup(host.close)
        self.dm = AsyncMock()
        self.dm.bot_name = "labrobot"
        self.model = AsyncMock(spec=["config", "propose"])
        self.model.config = ModelConfig("http://localhost:1234/v1", "local")
        self.model.propose = AsyncMock(return_value=Proposal("回答です"))
        self.router = Router(self.settings, self.db, host, self.model, self.dm)
        self.turns = []

        async def turn(home, scope, role, text, reply):
            self.turns.append((scope, role, text))
            return await reply([{"role": "user", "content": text}])

        self.enterContext(patch("ghostco.native_relay.turn", turn))
        self.addCleanup(self.check_read_only)
        self.addAsyncCleanup(self.router.close)

    def check_read_only(self):
        self.assertFalse(any(call.kwargs["approval"] for call in self.dm.send.await_args_list))
        with closing(sqlite3.connect(self.settings.ledger)) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM approvals").fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM jobs WHERE run_id != ''").fetchone())
        self.assertEqual(list(self.work.iterdir()), [])

    def scope(self, root="root"):
        return Scope("site", "owner", DM, root)

    async def send(self, pid, text, root="root"):
        await self.router.handle(Post(pid, DM, root, text))
        return self.db.latest(self.scope(root))

    def last(self):
        return self.dm.send.await_args.args[2]

    async def finish(self, root="root"):
        task = self.router.native.lines[self.scope(root)].task
        await asyncio.wait_for(task, 3)
        self.assertEqual(self.db.latest(self.scope(root)).state, "DONE")

    async def hold_first(self):
        entered, release = asyncio.Event(), asyncio.Event()

        async def propose(*args, **kwargs):
            entered.set()
            await asyncio.wait_for(release.wait(), 5)
            return Proposal("回答です")

        self.model.propose.side_effect = propose
        first = await self.send("root", "!ghost single 最初")
        await asyncio.wait_for(entered.wait(), 3)
        return first, release

    async def test_info_uses_the_thread_call_even_after_configuration_changes(self):
        name = "opencode-local/glm-4.7-flash:q4_K_M"
        self.model.config = ModelConfig("http://localhost:1234/v1", name)
        from ghostco.usage import capture_tokens

        async def report(*args, **kwargs):
            capture_tokens({"prompt_tokens": 119, "completion_tokens": 17})
            return Proposal("15台")

        self.model.propose.side_effect = report
        await self.send("root", "!ghost dev 台数は")
        await self.finish()
        self.model.config = ModelConfig("http://localhost:1234/v1", "other")
        await self.send("other", "!ghost qa 別の相談", "other")
        await self.finish("other")
        await self.send("history", "!ghost info")
        self.assertIn("開発", self.last())
        self.assertIn(f"`{name}`", self.last())
        self.assertIn("入力 119", self.last())
        self.assertIn("出力 17", self.last())
        self.assertIn("成功", self.last())
        for hidden in ("localhost", "other", "台数は", "15台"):
            self.assertNotIn(hidden, self.last())
        calls = self.dm.send.await_count
        await self.send("history", "!ghost info")
        self.assertEqual(self.dm.send.await_count, calls)
        await self.send("mismatch", "!ghost info", "fresh")
        self.assertNotIn(name, self.last())
        self.assertEqual(self.model.propose.await_count, 2)

    def test_info_is_bilingual_and_never_prints_credentials_or_guesses_counts(self):
        from ghostco.briefs import native_receipt

        empty = native_receipt("ミオ", "qa", None)
        self.assertIn("no model call", empty.en)
        self.assertIn("ありません", empty.ja)
        for hidden in ("https://example.invalid", "sk-testonly", "github_pat_example", "@mention"):
            call = {"model": hidden, "outcome": "failed", "input_tokens": 0, "output_tokens": None}
            receipt = native_receipt("ミオ", "qa", call)
            self.assertIn("Mio (QA)", receipt.en)
            self.assertIn("入力 0", receipt.ja)
            self.assertIn("Output unreported", receipt.en)
            self.assertNotIn(hidden, receipt.ja + receipt.en)
            self.assertIn("Failed", receipt.en)

    async def test_info_shows_pending_and_hides_unsafe_names(self):
        self.model.config = ModelConfig("http://localhost:1234/v1", "www.example.com")
        _, release = await self.hold_first()
        try:
            await self.send("info", "!ghost info")
            self.assertIn("未確定", self.last())
            self.assertNotIn("example", self.last())
            self.assertNotIn("成功", self.last())
        finally:
            release.set()
            await self.finish()
        await self.send("retry", "!ghost info")
        self.assertIn("成功", self.last())
        self.assertIn("未報告", self.last())
        self.assertNotIn("example", self.last())
        self.assertEqual(self.model.propose.await_count, 1)

    async def test_auto_routes_once_for_new_topic_and_never_for_followups(self):
        for root, question, expected in [
            ("first", "来客数を調べてください", "research"),
            ("second", "ログインの修正案は？", "dev"),
            ("third", "検品記録と一致していますか？", "qa"),
            ("fourth", "Summarize the latest research on this topic", "research"),
            ("fifth", "Which test cases should I run?", "qa"),
            ("sixth", "How should we implement this?", "dev"),
            ("seventh", "次の打ち合わせは何分後？", "single"),
            ("other", "修正案とテストの優先順位を教えて", "single"),
        ]:
            with self.subTest(root=root):
                await self.send(root, "!ghost auto " + question, root)
                self.assertIsNotNone(self.db.native_binding(self.scope(root)))
                await self.finish(root)
                self.assertEqual(self.turns[-1][1:], (expected, question))
                await self.send(root + "b", "検品とテストの条件も調査して", root)
                await self.finish(root)
                self.assertEqual(self.turns[-1][1], expected)
                await self.send(root + "c", "!ghost auto 新たに調査", root)
                self.assertIn("新しい", self.last())
        self.assertEqual(len(self.turns), 16)
        self.assertEqual(self.model.propose.await_count, 16)

    async def test_auto_refuses_unconfirmed_remote_destinations_and_commands(self):
        self.model.config = ModelConfig("https://models.example.org/v1", "test", "OFFLINE_API_KEY")
        await self.send("root", "!ghost auto この記録と照合して")
        self.assertIn("接続先", self.last())
        self.assertIn("!models", self.last())
        self.assertIsNone(self.db.native_binding(self.scope()))
        self.model.config = ModelConfig("http://127.0.0.1:1234/v1", "test")
        for i, bad in enumerate(("!stop", "@all 実行", "＠担当", "!approve 12345678", "a" * 4001)):
            other = f"bad{i}"
            await self.send(other, "!ghost auto " + bad, other)
            self.assertIsNone(self.db.native_binding(self.scope(other)))
        self.assertEqual(self.turns, [])
        self.model.propose.assert_not_awaited()

    async def test_followup_keeps_role_and_duplicate_posts_do_not_replay(self):
        await self.send("root", "!ghost single 質問")
        await self.send("root", "!ghost single 質問")
        await self.finish()
        self.assertIn("回答です", self.last())
        await self.send("next", "続き")
        await self.finish()
        count = self.dm.send.await_count
        await self.send("next", "続き")
        self.assertEqual(self.dm.send.await_count, count)
        await self.send("change", "!ghost dev 別役")
        self.assertIn("新しい", self.last())
        await self.send("dev", "!ghost dev 別役", "dev")
        await self.finish("dev")
        await self.send("more", "再質問", "dev")
        await self.finish("dev")
        self.assertEqual(self.dm.send.await_args.args[:2], (DM, "dev"))
        self.assertEqual(
            self.turns,
            [
                (self.scope(), "single", "質問"),
                (self.scope(), "single", "続き"),
                (self.scope("dev"), "dev", "別役"),
                (self.scope("dev"), "dev", "再質問"),
            ],
        )
        self.assertEqual(self.model.propose.await_count, 4)
        self.assertTrue(all(c.kwargs["report"] for c in self.model.propose.await_args_list))

    async def test_other_thread_finishes_while_first_has_fifo_backlog(self):
        first, release = await self.hold_first()
        second = await self.send("second", "次")
        await self.send("third", "最後")
        self.model.propose.side_effect = None
        await self.send("qa", "!ghost qa 並行", "qa")
        await self.finish("qa")
        self.assertEqual(self.db.get(first.job_id).state, "PLANNING")
        self.assertEqual(self.db.get(second.job_id).state, "RECEIVED")
        await self.send("queue", "!ghost queue")
        self.assertIn("順番待ち 2件", self.last())
        line = self.router.native.lines[self.scope()]
        release.set()
        for _ in range(3):
            if line.task is None:
                break
            await asyncio.wait_for(line.task, 3)
        self.assertFalse(self.router.native.lines)
        self.assertEqual([t[2] for t in self.turns], ["最初", "並行", "次", "最後"])
        self.assertEqual(self.db.get(second.job_id).state, "DONE")
        self.assertEqual(self.db.latest(self.scope()).state, "DONE")

    async def test_pause_clear_and_resume(self):
        first, release = await self.hold_first()
        waiting = await self.send("wait", "待機")
        await self.send("pause", "!ghost pause")
        task = self.router.native.lines[self.scope()].task
        release.set()
        await asyncio.wait_for(task, 3)
        self.assertEqual(self.db.get(first.job_id).state, "DONE")
        await self.send("queue", "!ghost queue")
        self.assertIn("保留中", self.last())
        self.assertIn("順番待ち 1件", self.last())
        await self.send("clear", "!ghost clear")
        self.assertEqual(self.db.get(waiting.job_id).state, "CANCELLED")
        await self.send("later", "再開後")
        self.assertIsNone(self.router.native.lines[self.scope()].task)
        await self.send("resume", "!ghost resume")
        await self.finish()
        self.assertEqual([t[2] for t in self.turns], ["最初", "再開後"])

    async def test_stop_cancels_current_and_waiting(self):
        first, _ = await self.hold_first()
        waiting = await self.send("wait", "待機")
        await self.send("stop", "!stop")
        self.assertIn("2件", self.last())
        for job in (first, waiting):
            self.assertEqual(self.db.get(job.job_id).state, "CANCELLED")
        self.assertFalse(self.router.native.lines)
        self.assertEqual(self.model.propose.await_count, 1)

    async def test_close_cancels_all_threads_and_paused_queue(self):
        first, _ = await self.hold_first()
        await self.send("pause", "!ghost pause")
        waiting = await self.send("wait", "待機")
        other = await self.send("other", "!ghost research 調査", "other")
        await asyncio.wait_for(self.router.close(), 3)
        for job in (first, waiting, other):
            self.assertEqual(self.db.get(job.job_id).state, "CANCELLED")
        self.assertFalse(self.router.native.lines)

    async def test_changed_endpoint_cannot_receive_history(self):
        original = await self.send("root", "!ghost single 質問")
        await self.finish()
        self.model.config = ModelConfig("http://localhost:5678/v1", "local")
        latest = await self.send("next", "続き")
        self.assertIn("接続先", self.last())
        self.assertEqual(latest.job_id, original.job_id)
        self.assertEqual(len(self.turns), 1)
        self.assertEqual(self.model.propose.await_count, 1)
        self.assertFalse(self.router.native.lines)

    async def test_room_case_and_bound_private_topic_reject_native(self):
        office = Office({ROOM: ("G", ["owner", "bot", "member"])}, self.db, "site", "owner")
        self.router.office = office
        room = Scope("site", "owner", ROOM, "r" * 26)
        office.bind(room, DM, TOPIC)
        command = "!ghost single 質問"
        await self.router.handle(Post(room.root, ROOM, room.root, command, office=True))
        await self.router.handle(Post("unmarked", ROOM, "unmarked", command))
        await self.send("topic-reply", command, TOPIC)
        self.assertIn("元の部屋", self.last())
        case = self.db.receive(self.scope(), "root", str(self.work))
        latest = await self.send("case-reply", command)
        self.assertEqual(latest, case)
        for scope in (room, self.scope(TOPIC), self.scope()):
            self.assertIsNone(self.db.native_binding(scope))
        self.assertFalse(self.router.native.lines)
        self.assertIsNone(self.router.active)
        self.assertFalse(self.turns)
        self.model.propose.assert_not_awaited()

    async def test_invalid_or_unavailable_requests_never_reach_model(self):
        for pid, text in [
            ("invalid", "!ghost unknown 質問"),
            ("approval", "!ghost single !approve deadbeef"),
            ("mention", "!ghost dev ＠担当"),
            ("long", "!ghost qa " + "あ" * 4001),
        ]:
            self.assertIsNone(await self.send(pid, text, pid))
        self.runtime.rmdir()
        self.assertIsNone(await self.send("root", "!ghost single 質問"))
        self.assertIn("native install", self.last())
        self.assertEqual(self.dm.send.await_count, 5)
        self.assertFalse(self.turns)
        self.model.propose.assert_not_awaited()

    async def test_model_cannot_request_approval_or_execution(self):
        self.model.propose.side_effect = [
            Proposal("実行", "print(1)"),
            Proposal("!approve deadbeef"),
        ]
        for root in ("program", "vote"):
            job = await self.send(root, "!ghost single 質問", root)
            await asyncio.wait_for(self.router.native.lines[self.scope(root)].task, 3)
            self.assertEqual(self.db.get(job.job_id).state, "FAILED")
            self.assertIn("承認", self.last())
            self.assertNotIn("deadbeef", self.last())

    async def test_overflow_is_rejected_before_creating_a_job(self):
        await self.hold_first()
        queued = [await self.send(f"wait{i}", f"質問{i}") for i in range(5)]
        self.assertEqual(len({job.job_id for job in queued}), 5)
        self.assertEqual(await self.send("overflow", "入らない質問"), queued[-1])
        self.assertIn("5件の順番待ち", self.last())
        for root in ("two", "three", "four"):
            self.assertIsNotNone(await self.send(root, "!ghost single 相談", root))
        self.assertIsNone(await self.send("five", "!ghost single 相談", "five"))
        self.assertIn("4件の会話", self.last())
        self.assertIsNone(self.db.native_binding(self.scope("five")))
        self.assertEqual(len(self.router.native.lines), 4)
        await self.router.close()
        self.assertNotIn(self.scope("five"), [t[0] for t in self.turns])
        self.assertNotIn("入らない質問", [t[2] for t in self.turns])
        for job in queued:
            self.assertEqual(self.db.get(job.job_id).state, "CANCELLED")

    async def test_notes_only_in_bound_thread_without_model_or_duplicate(self):
        with patch("ghostco.native_relay.note", new=AsyncMock(return_value="保存済み")) as note:
            await self.send("new", "!ghost remember sample 席数", "new")
            note.assert_not_called()
            await self.send("root", "!ghost qa 席数の確認")
            await self.finish()
            self.model.propose.reset_mock()
            await self.send("memo", "!ghost remember sample 席数")
            self.assertEqual(self.last(), "保存済み")
            await self.send("memo", "!ghost remember sample 席数")
            await self.send("bad", "!ghost forget *")
            await self.send("else", "!ghost recall sample", "elsewhere")
            note.assert_awaited_once_with(
                self.settings.home, self.scope(), "qa", "!ghost remember sample 席数"
            )
            self.model.propose.assert_not_awaited()

    async def test_use_passes_only_named_note_once_and_does_not_save_it_as_question(self):
        await self.send("root", "!ghost dev 始めます")
        await self.finish()
        question = "18台中3台が検品中です。貸せるのは何台ですか。"
        memo = "検品中は引く"
        with patch("ghostco.native_relay.note_value", return_value=memo) as read:
            await self.send("use", f"!ghost use 検品 {question}")
            await self.finish()
            read.assert_awaited_once_with(self.settings.home, self.scope(), "dev", "検品")
            args = self.model.propose.await_args.args
            self.assertNotIn(memo, args[0])
            self.assertIn(memo, args[1][-1]["content"])
            self.assertTrue(args[1][-1]["content"].endswith(question))
            self.assertEqual(self.turns[-1], (self.scope(), "dev", question))
            await self.send("use", f"!ghost use 検品 {question}")
            await self.send("ordinary", "通常の続き")
            await self.finish()
            self.assertNotIn(memo, str(self.model.propose.await_args))
            self.assertEqual(read.await_count, 1)
            self.assertEqual(self.model.propose.await_count, 3)

    async def test_use_missing_invalid_and_busy_notes_never_call_the_model(self):
        await self.send("root", "!ghost research 開始")
        await self.finish()
        with patch("ghostco.native_relay.note_value", return_value=None) as read:
            await self.send("missing", "!ghost use 検品 質問")
            await self.finish()
            self.assertIn("メモが見つかりません", self.last())
            for i, invalid in enumerate(("!", "@test", "＠test", "", "a" * 4001)):
                await self.send(f"bad{i}", f"!ghost use 検品 {invalid}")
            await self.send("invalid", "!ghost use ../other 質問")
            await self.send("else", "!ghost use 検品 質問", "else")
            await self.send("pause", "!ghost pause")
            await self.send("held", "!ghost use 検品 質問")
            self.assertIn("保留", self.last())
            self.assertEqual(read.await_count, 1)
            self.assertEqual(self.model.propose.await_count, 1)
            self.assertFalse(self.router.native.lines[self.scope()].waiting)

    async def test_use_rejects_changed_route_before_retrieving_text(self):
        await self.send("root", "!ghost single 開始")
        await self.finish()
        self.model.config = ModelConfig("http://localhost:5678/v1", "local")
        with patch("ghostco.native_relay.note_value") as read:
            await self.send("changed", "!ghost use 検品 質問")
            read.assert_not_called()
        self.assertIn("転送していません", self.last())
        self.assertEqual(self.model.propose.await_count, 1)

    async def test_running_session_rejects_note_change(self):
        _, release = await self.hold_first()
        with patch("ghostco.native_relay.note", new=AsyncMock()) as note:
            await self.send("busy", "!ghost forget name")
            self.assertIn("回答後", self.last())
            note.assert_not_called()
        release.set()
        await self.finish()

    async def test_manage_paused_requests_by_reference(self):
        await self.send("root", "!ghost single 最初")
        await self.finish()
        await self.send("hold", "!ghost pause")
        self.assertIn("保留", self.last())
        a = await self.send("a", "火曜の予定")
        b = await self.send("b", "不要な相談")
        c = await self.send("c", "優先の相談")
        line = self.router.native.lines[self.scope()]
        self.assertIsNone(line.task)

        def key(job):
            ident = job.job_id.upper()
            return f"Q-{ident[:4]}-{ident[4:8]}-{ident[8:12]}"

        self.assertIn(key(c), self.last())
        await self.send("show", "!ghost queue")
        self.assertIn("順番待ち 3件", self.last())
        self.assertLess(self.last().index(key(a)), self.last().index(key(c)))
        self.assertNotIn("火曜の予定", self.last())
        self.assertRegex(self.last(), r"^\*\*[^*\n]+\*\*\n")
        await self.send("change", f"!ghost edit {key(a)} 水曜の予定")
        self.assertIn(key(a), self.last())
        await self.send("remove", f"!ghost remove {key(b)}")
        self.assertEqual(self.db.get(b.job_id).state, "CANCELLED")
        await self.send("remove", f"!ghost remove {key(c)}")
        await self.send("top", f"!ghost first {key(c)}")
        self.assertIsNone(line.task)
        await self.send("check", "!ghost queue")
        self.assertLess(self.last().index(key(c)), self.last().index(key(a)))
        await self.send("now", f"!ghost send {key(c)}")
        await asyncio.wait_for(line.task, 3)
        self.assertTrue(line.paused)
        self.assertEqual(self.db.get(c.job_id).state, "DONE")
        self.assertEqual(self.db.get(a.job_id).state, "RECEIVED")
        await self.send("stale", f"!ghost remove {key(c)}")
        self.assertIn("見つかりません", self.last())
        await self.send("resume", "!ghost resume")
        await asyncio.wait_for(line.task, 3)
        self.assertEqual([t[2] for t in self.turns], ["最初", "優先の相談", "水曜の予定"])
        self.assertEqual(self.db.get(a.job_id).state, "DONE")

    async def test_queue_refuses_wrong_scope_commands_and_early_dispatch(self):
        _, release = await self.hold_first()
        waiting = await self.send("a", "waiting")
        line = self.router.native.lines[self.scope()]
        ident = waiting.job_id.upper()
        ref = f"Q-{ident[:4]}-{ident[4:8]}-{ident[8:12]}"
        await self.send("early", f"!ghost send {ref}")
        self.assertIn("回答中", self.last())
        for i, value in enumerate(("!approve bad", "@all", "＠全員", "", "a" * 4001)):
            await self.send(f"bad{i}", f"!ghost edit {ref} {value}")
            self.assertNotIn("差し替えました", self.last())
        await self.send("wrong", f"!ghost remove {ref}", "elsewhere")
        self.assertEqual([t for _, t in line.waiting], ["waiting"])
        await self.send("pause", "!ghost pause")
        release.set()
        await asyncio.wait_for(line.task, 3)
        self.assertEqual(self.db.get(waiting.job_id).state, "RECEIVED")
        await self.send("stop", "!stop")
        self.assertEqual(self.db.get(waiting.job_id).state, "CANCELLED")
        self.assertEqual(self.model.propose.await_count, 1)

    def test_empty_notes_explains_state_and_next_action(self):
        from ghostco.native_notes import receipt

        message = receipt("!ghost notes", [])
        self.assertIn("メモはありません", message.ja)
        self.assertIn("!ghost remember", message.ja)
        self.assertIn("No notes", message.en)
        self.assertEqual(message.ja.split("`")[1::2], message.en.split("`")[1::2])

    def test_localized_queue_keeps_all_references_and_commands(self):
        from types import SimpleNamespace

        from ghostco.native_waiting import listing

        jobs = [(SimpleNamespace(job_id=f"{i:032x}"[::-1]), "private") for i in range(5)]
        for paused in (False, True):
            msg = listing(SimpleNamespace(waiting=jobs, current=None, paused=paused))
            self.assertEqual(msg.ja.split("`")[1::2], msg.en.split("`")[1::2])
            self.assertNotIn("private", msg.ja + msg.en)
