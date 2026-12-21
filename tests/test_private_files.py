"""Real router, ledger and local test host with an in-memory Mattermost boundary."""

import asyncio
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
from test_records import BOT, CHANNEL, CODE, Store

from ghostco import harnesses
from ghostco.config import Settings
from ghostco.host import Host
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Mattermost, Post
from ghostco.model import Model, ModelConfig, Proposal, ProviderError
from ghostco.router import Router

ROOT = "r" * 26
OWNER = "o" * 26
SOURCE = 'from pathlib import Path\nPath("visited").write_text("once")\n'


class Boundary(Mattermost):
    def __init__(self):
        super().__init__("https://mm.example", OWNER, "test")
        self.store = Store()
        self.valid = True
        self.prompts = asyncio.Queue()
        self.sent = []

    async def check_owner(self):
        return "ja"

    async def _login(self):
        self._bot = BOT

    async def _dm(self, channel):
        return channel == CHANNEL and self.valid

    async def _root(self, channel, root, *, bot=False):
        return root == ROOT

    async def _deliver(self, channel, root, message, props=None):
        self.sent.append((channel, root, message, props or {}))
        match = re.search(r"!approve ([\da-f]{8})", message)
        if match:
            self.prompts.put_nowait(match[1])
        return "p" * 26


class FileTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name)
        self.work = base / "work"
        self.work.mkdir()
        self.result = self.work / "visited"
        cfg = Settings(base / "home", self.work, "https://mm.example", OWNER, "")
        self.ledger = Ledger(cfg.ledger)
        self.host = Host(cfg.home / "host", unsafe_local=True)
        self.addCleanup(self.host.close)
        self.dm = Boundary()
        await self.dm._client.aclose()
        self.dm._client = httpx.AsyncClient(transport=httpx.MockTransport(self.dm.store.handle))
        self.addAsyncCleanup(self.dm.close)
        self.model = AsyncMock()
        self.model.propose.side_effect = [
            Proposal("原文を保存", SOURCE),
            Proposal("書き込みを確認しました。"),
        ]
        self.router = Router(cfg, self.ledger, self.host, self.model, self.dm)
        self.addAsyncCleanup(self.router.close)
        self.scope = Scope(cfg.site, OWNER, CHANNEL, ROOT)

    async def start(self):
        await self.router.handle(Post(ROOT, CHANNEL, ROOT, "作業して"))
        self.task = self.router.active.task

    async def vote(self, ticket):
        await self.router.handle(Post("v" * 26, CHANNEL, ROOT, "!approve " + ticket))
        await asyncio.wait_for(self.task, 5)

    async def test_limit_reaches_the_owner_without_disclosing_the_response(self):
        calls = []

        def refuse(request):
            calls.append(request)
            return httpx.Response(429, text="private-outage-details")

        self.router.model = Model(
            ModelConfig("http://127.0.0.1:8123/v1", "local"),
            transport=httpx.MockTransport(refuse),
        )
        await self.start()
        await asyncio.wait_for(self.task, 5)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.ledger.latest(self.scope).state, "FAILED")
        self.assertEqual(len(self.dm.sent), 1)
        channel, root, summary, props = self.dm.sent[0]
        self.assertEqual((channel, root, props["ghostco_kind"]), (CHANNEL, ROOT, "result"))
        self.assertEqual(props["ghostco_brief"], "warning")
        self.assertIn("リン", summary)
        self.assertIn("時間を置", summary)
        self.assertIn("`!models`", summary)
        self.assertIn("Provider limit", props["ghostco_alt"])
        [file] = json.loads(props["ghostco_drive"])
        for text in (summary, self.dm.store.data[file["id"]].decode()):
            self.assertIn("利用制限", text)
            self.assertNotIn("private-outage-details", text)
            self.assertNotIn("127.0.0.1", text)
        self.assertFalse(self.result.exists())

    async def test_parallel_provider_failure_names_the_failing_employee(self):
        # The first task fails after the other two have entered their model calls.
        self.model.config = ModelConfig("http://localhost:11434/v1", "demo")
        all_started = asyncio.Event()
        seen = []

        async def respond(instructions, *args, **kwargs):
            role = instructions.split("。")[0].split()[-1]
            seen.append(role)
            if len(seen) == 3:
                all_started.set()
            await all_started.wait()
            if role == "research":
                raise ProviderError("authentication")
            return Proposal("確認します")

        self.model.propose.side_effect = respond
        await self.router.handle(Post(ROOT, CHANNEL, ROOT, "!consult 調べるポイント"))
        await asyncio.wait_for(self.router.active.task, 5)
        self.assertCountEqual(seen, ["research", "dev", "qa"])
        [(_, _, body, props)] = self.dm.sent
        self.assertIn("シオリ (research)", body)
        self.assertIn("Shiori (research)", props["ghostco_alt"])
        self.assertNotIn("No other model received", props["ghostco_alt"])
        self.assertEqual(self.ledger.latest(self.scope).state, "FAILED")

    def install_directory(self):
        home = self.router.settings.home
        targets = {f"connection_{n}": "setup" for n in range(20)}
        harnesses.install(
            home,
            {
                "version": 1,
                "instances": targets,
                "default": "connection_0",
                "roles": {"dev": "connection_1"},
            },
        )
        model = Model(ModelConfig("http://localhost:11434/v1", "qwen2.5:3b"))
        self.router.harnesses = harnesses.Registry.load(home, model)

    async def test_unavailable_private_storage_keeps_assignments_and_no_phantom_button(self):
        self.install_directory()
        self.dm.store.conflict = 1
        await self.router.handle(Post(ROOT, CHANNEL, ROOT, "!models"))
        [(_, _, body, props)] = self.dm.sent
        self.assertIn("保存できません", body)
        self.assertNotIn("下の本人用資料", body)
        self.assertNotIn("ghostco_drive", props)
        self.assertIn("could not be saved", props["ghostco_alt"])
        for name in ("リン", "シオリ", "タクミ", "ミオ", "`connection_1`"):
            self.assertIn(name, body)
        self.model.propose.assert_not_awaited()

    async def test_owner_gets_short_directory_and_all_ids_in_a_private_file(self):
        self.install_directory()
        await self.router.handle(Post(ROOT, CHANNEL, ROOT, "!models"))
        [(_, _, body, props)] = self.dm.sent
        self.assertEqual(props["ghostco_reader"], OWNER)
        self.assertEqual(props["ghostco_brief"], "directory")
        self.assertEqual(props["ghostco_kind"], "details")
        self.assertLessEqual(len(body), 600)
        for name in ("リン", "シオリ", "タクミ", "ミオ", "`connection_1`"):
            self.assertIn(name, body)
        [file] = json.loads(props["ghostco_drive"])
        detail = self.dm.store.data[file["id"]].decode()
        self.assertIn("connection_19", detail)
        self.assertIn("qwen2.5:3b", detail)
        self.model.propose.assert_not_awaited()

    async def test_pages_and_decision_have_same_case_and_patch_hint(self):
        patch = "P" + "d4" * 31 + "0"
        for page in (1, 2):
            text = f"変更と検査　{page}/2　QA 合格・未反映\n│ abc\n"
            self.assertTrue(
                await self.router.reply(self.scope, text, kind="review", revision=patch)
            )
            caption = self.dm.sent[-1][2]
            self.assertIn("全ページ", caption)
            self.assertIn(patch[:9], caption)
            self.assertNotIn(patch, caption)
            self.assertIn("!review 2" if page == 1 else "変更できません", caption)
            case = re.search(r"案件 G-[0-9A-F]{4}-[0-9A-F]{4}", caption)[0]
        text = f"再修正を記録しました。元の作業先には未反映です。\n提出版 {patch}\n変更点を添えて、新しい依頼を送ってください。"
        self.assertTrue(await self.router.reply(self.scope, text, kind="decision", revision=patch))
        caption = self.dm.sent[-1][2]
        for hint in (case, "新しい依頼", patch[:9], "未反映"):
            self.assertIn(hint, caption)
        self.assertNotIn(patch, caption)
        self.assertFalse(
            await self.router.reply(self.scope, text, kind="decision", revision="!approve abcdef12")
        )
        self.assertEqual(len(self.dm.sent), 3)
        self.model.propose.assert_not_awaited()

    async def test_help_leads_to_a_task_and_never_offers_a_vote(self):
        await self.router.handle(Post(ROOT, CHANNEL, ROOT, "!help"))
        [(_, _, body, props)] = self.dm.sent
        self.assertEqual(props["ghostco_brief"], "help")
        self.assertIn("**新しい依頼**", body)
        for value in (body, props["ghostco_alt"]):
            for cmd in (
                "!status",
                "!stop",
                "!members",
                "!models",
                "!review",
                "!desk",
                "!profile",
                "!check",
                "!ask",
            ):
                self.assertIn("`" + cmd, value)
            self.assertNotIn("!approve", value)
        self.assertIsNone(self.ledger.latest(self.scope))

    async def test_ordinary_brief_stays_inline_with_no_job(self):
        await self.router.handle(Post(ROOT, CHANNEL, ROOT, "!desk"))
        [(_, _, body, props)] = self.dm.sent
        self.assertTrue(body.startswith("**本人用メニュー**"))
        self.assertEqual(props["ghostco_brief"], "menu")
        self.assertIn("**Owner tools**", props["ghostco_alt"])
        self.assertFalse(self.dm.store.rows)
        self.assertIsNone(self.ledger.latest(self.scope))

    async def test_original_is_private_and_report_is_separate(self):
        await self.start()
        token = await asyncio.wait_for(self.dm.prompts.get(), 3)
        self.assertFalse(self.result.exists())
        _, _, text, props = self.dm.sent[-1]
        self.assertRegex(text, r"案件 G-[0-9A-F]{4}-[0-9A-F]{4}")
        self.assertIn("固定作業先", text)
        self.assertIn("今回の実行だけ", text)
        self.assertNotIn("Path(", text)
        self.assertNotIn("J-", text)
        self.assertNotIn("Python 全文", text)
        self.assertEqual(props["ghostco_kind"], "approval")
        code, terms = json.loads(props["ghostco_drive"])
        self.assertEqual(self.dm.store.data[code["id"]], SOURCE.encode())
        self.assertIn("固定作業先", self.dm.store.data[terms["id"]].decode())
        self.assertNotIn(token, self.dm.store.data[terms["id"]].decode())
        await self.vote(token)
        self.assertEqual(self.result.read_text(), "once")
        await self.router.handle(Post("s" * 26, CHANNEL, ROOT, "!status"))
        self.assertEqual(
            [p[3].get("ghostco_kind") for p in self.dm.sent],
            ["approval", "progress", "result", "status"],
        )
        for channel, root, text, props in self.dm.sent:
            self.assertEqual((channel, root), (CHANNEL, ROOT))
            self.assertEqual(props["ghostco_reader"], OWNER)
            self.assertNotIn("attachments", props)
            self.assertNotRegex(text, r"```|J-|[a-f0-9]{30}|Path\(")
            for item in json.loads(props["ghostco_drive"]):
                self.assertEqual(set(item), {"id", "name", "version"})
                self.assertIn(item["id"], self.dm.store.data)

    async def test_modified_after_issue_never_executes(self):
        await self.start()
        token = await asyncio.wait_for(self.dm.prompts.get(), 3)
        self.assertEqual(len(self.dm.store.rows), 2)
        self.dm.store.data[self.dm.store.rows[-1]["id"]] = CODE.encode()
        await self.vote(token)
        self.assertFalse(self.result.exists())
        self.assertNotEqual(self.ledger.latest(self.scope).state, "DONE")

    async def test_missing_permissions_and_partial_write_never_offer_a_vote(self):
        self.dm.store.conflict = 2
        await self.start()
        await asyncio.wait_for(self.task, 3)
        self.assertTrue(self.dm.prompts.empty())
        self.assertFalse(self.result.exists())
        self.assertNotIn("Path(", str(self.dm.sent))
        self.assertEqual(self.ledger.latest(self.scope).state, "FAILED")

    async def test_wrong_dm_has_no_file_access(self):
        self.dm.valid = False
        await self.start()
        await asyncio.wait_for(self.task, 3)
        self.assertFalse(self.dm.store.rows)
        self.assertFalse(self.dm.sent)

    async def test_single_chat_turn_is_one_reply_without_documents(self):
        self.model.propose.side_effect = [Proposal("桜会議室です。")]
        await self.start()
        await asyncio.wait_for(self.task, 3)
        self.assertEqual([m[2] for m in self.dm.sent], ["桜会議室です。"])
        self.assertFalse(self.dm.store.rows)

    async def test_short_follow_up_does_not_include_execution_instructions(self):
        self.model.propose.side_effect = [Proposal("4月17日")]
        await self.router.handle(
            Post(ROOT, CHANNEL, ROOT, "利用開始日は4月17日です。日付だけ教えて。")
        )
        await asyncio.wait_for(self.router.active.task, 3)
        call = self.model.propose.await_args
        self.assertTrue(call.kwargs["report"])
        self.assertNotIn("Python", call.args[0])
        self.assertEqual([m[2] for m in self.dm.sent], ["4月17日"])
        self.assertFalse(self.dm.store.rows)

    async def test_browser_question_returns_just_the_answer(self):
        self.router.browser = Mock()
        self.router.browser.select.return_value = "public"
        self.router.browser.ask = AsyncMock(return_value="今日の会場は青葉会議室です。")
        await self.router.handle(Post(ROOT, CHANNEL, ROOT, "!profile public"))
        self.dm.sent.clear()
        await self.router.handle(Post("q" * 26, CHANNEL, ROOT, "!ask 今日の会場は？"))
        await asyncio.wait_for(self.router.active.task, 3)
        self.assertEqual([m[2] for m in self.dm.sent], ["今日の会場は青葉会議室です。"])
        self.assertEqual(self.dm.sent[0][3], {"ghostco_kind": "answer", "ghostco_reader": OWNER})
        self.assertFalse(self.dm.store.rows)

    async def test_just_one_field_is_quoted_from_the_answer(self):
        for n, (question, reply, want) in enumerate(
            [
                ("日付だけ教えて", "受付開始は8月11日です。", "8月11日"),
                ("会社名だけ教えて", "会社名：北村商事", "北村商事"),
                ("会場名だけ短く教えて", "会場は梅会館です。", "梅会館"),
                ("開催日を一文で教えて", "次回は8月11日です。", "次回は8月11日です。"),
                ("日付だけ教えて", "5月5日か5月6日です。", "5月5日か5月6日です。"),
                ("日付だけ教えて", "4月2日かもしれません。", "4月2日かもしれません。"),
                (
                    "日付だけ教えて",
                    "当初の4月2日は変更されました。",
                    "当初の4月2日は変更されました。",
                ),
                (
                    "会場名だけ教えて",
                    "会場は未定です。候補は梅会館です。",
                    "会場は未定です。候補は梅会館です。",
                ),
                ("会場名だけ教えて", "会場は未定です。", "会場は未定です。"),
                ("会場名のみ教えて", "会場は月の間か松の間です。", "会場は月の間か松の間です。"),
                ("日付だけ教えて", "仮の予定は3月21日です。", "仮の予定は3月21日です。"),
                ("日付だけ教えて", "誤りは2月2日です。", "誤りは2月2日です。"),
            ]
        ):
            with self.subTest(question=question, reply=reply):
                self.model.propose.side_effect = [Proposal(reply)]
                await self.router.handle(
                    Post(ROOT if not n else str(n) * 26, CHANNEL, ROOT, question)
                )
                await asyncio.wait_for(self.router.active.task, 3)
                self.assertEqual(self.dm.sent[-1][2], want)
