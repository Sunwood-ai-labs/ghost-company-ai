import asyncio
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from ghostco.config import Settings
from ghostco.host import Host, Result
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.model import Proposal
from ghostco.names import Names
from ghostco.office import Office
from ghostco.router import Router


def fixture(base):
    repo = base / "repo"
    repo.mkdir()
    (repo / "settings.json").write_bytes(b'{"login_timeout_seconds":1}')
    for args in [["init", "-q"], ["add", "settings.json"], ["commit", "-qm", "fixture"]]:
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Lab",
                "-c",
                "user.email=lab@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=repo,
            timeout=6,
            check=True,
            capture_output=True,
        )
    examples = Path(__file__).resolve().parents[1] / "examples"
    return repo, examples / "roster.example.json", examples / "checks.example.json"


O, B, C, M, D, R, P = (c * 26 for c in "obcmdrp")


class Chat:
    bot_name = "labrobot"

    def __init__(self):
        self.private = []
        self.notices = []
        self.tickets = asyncio.Queue()
        self.topics = []
        self.valid = True
        self.available = True

    async def open_topic(self, text):
        self.parent = text
        if not self.available:
            raise RuntimeError("DM unavailable")
        self.trust_topic(D, P)
        return D, P

    def trust_topic(self, channel, root):
        self.topics.append((channel, root))

    async def send(self, channel, root, text, *, approval=False, origin=None):
        self.origin = origin
        self.private.append((channel, root, text))
        if approval:
            self.tickets.put_nowait(re.search(r"!approve ([a-f0-9]{8})", text)[1])

    async def announce(
        self, channel, root, text, *, owner_entry=False, role=None, names=None, state=None
    ):
        self.owner_entry = owner_entry
        self.room_state = state
        self.people = names
        assert channel == C
        if not self.valid:
            raise RuntimeError("membership changed")
        self.notices.append((root, text))

    async def validate_room(self, channel, root):
        return self.valid and channel == C


class OfficeRouterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        repo, roster, checks = fixture(base)
        self.team = (roster, checks)
        self.cfg = Settings(base / "home", repo, "lab", O, "")
        self.db = Ledger(self.cfg.ledger)
        self.host = Host(self.cfg.home / "host", unsafe_local=True)
        self.addCleanup(self.host.close)
        path = base / "rooms.json"
        path.write_text(
            json.dumps({"rooms": [{"type": "G", "members": [O, B, M], "channel_id": C}]})
        )
        self.office = Office.load(path, self.db, "lab", O)
        self.chat = Chat()
        self.model = AsyncMock()
        self.model.propose.return_value = Proposal("private detail", "print('private program')")
        self.browser = Mock()
        self.browser.select.return_value = "work"
        self.browser.ask = AsyncMock(return_value="private research")
        self.scope = Scope("lab", O, C, R)
        self.start()

    def start(self, speakers=None):
        self.router = Router(
            self.cfg,
            self.db,
            self.host,
            self.model,
            self.chat,
            browser=self.browser,
            team=self.team,
            office=self.office,
            speakers=speakers,
        )
        self.addAsyncCleanup(self.router.close)

    async def group(self, command, pid=R, root=R):
        await self.router.handle(Post(pid, C, root, command, office=True))

    async def dm(self, command, pid, root=P):
        await self.router.handle(Post(pid, D, root, command))

    async def ticket(self):
        # An actual Git checkout and a child process run between Dev and QA.
        # Surface an early exit immediately instead of reporting a queue timeout.
        producer = self.router.active.task
        reader = asyncio.create_task(self.chat.tickets.get())
        try:
            done, _ = await asyncio.wait(
                {reader, producer}, timeout=15, return_when=asyncio.FIRST_COMPLETED
            )
            if reader in done:
                return reader.result()
            if producer in done:
                await producer
                self.fail(f"Job finished before approval ({self.db.latest(self.scope).state})")
            self.fail(f"No ticket after 15 seconds ({self.db.latest(self.scope).state})")
        finally:
            if not reader.done():
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)

    def clean_room(self):
        public = str(self.chat.notices)
        for forbidden in [
            "!approve",
            "!reject",
            "private",
            "settings.json",
            "LOGIN_TIMEOUT",
            "python exact",
            "J-",
        ]:
            self.assertNotIn(forbidden, public)
        self.assertTrue(all((c, p) == (D, P) for c, p, _ in self.chat.private))

    def enable_speakers(self):
        ids = {"Research": "x" * 26, "Dev": "y" * 26, "QA": "z" * 26}
        path = self.cfg.home.parent / "team-room.json"
        path.write_text(
            json.dumps(
                {
                    "rooms": [{"type": "P", "members": [O, B, *ids.values()], "channel_id": C}],
                    "speakers": ids,
                }
            )
        )
        self.office = Office.load(path, self.db, "lab", O)
        speakers = Mock(aliases={"anne_lab": "research", "dev.jun": "dev", "qa_lab": "qa"})
        speakers.announce = AsyncMock()
        self.start(speakers)
        return speakers

    async def test_friendly_name_and_private_chat(self):
        await self.group("!members", "roster")
        for label in ("リン（受付）", "シオリ（調査）", "タクミ（開発）", "ミオ（QA）"):
            self.assertIn(label, self.chat.notices[-1][1])
        await self.group("@しおり 資料を見て")
        await asyncio.wait_for(self.router.active.task, 4)
        self.assertIn("シオリ（調査）", self.chat.notices[1][1])
        self.assertIn("リン", self.chat.notices[-1][1])
        self.browser.ask.assert_awaited_once()
        self.model.propose.assert_not_called()
        await self.dm("@タクミ 追加の仕事", "forbidden")
        self.assertIsNone(self.router.active)
        await self.dm("!members", "h", "h")
        self.assertIn("ミオ（QA）", self.chat.private[-1][-1])
        await self.dm("@シオリ、資料を調査", "x", "x")
        await asyncio.wait_for(self.router.active.task, 4)
        self.assertEqual(self.browser.ask.await_count, 2)
        self.model.propose.assert_not_called()
        self.assertEqual(self.chat.private[-1][:2], (D, "x"))
        self.assertIn("private research", self.chat.private[-1][-1])
        await self.dm("同じ資料をもう一度調べて", "y", "x")
        await asyncio.wait_for(self.router.active.task, 4)
        self.assertEqual(self.browser.ask.await_count, 3)
        self.model.propose.assert_not_called()
        self.assertIn("private research", self.chat.private[-1][-1])

    async def test_names_can_change_without_changing_room_authority(self):
        self.router.names = Names(Research="スズ")
        await self.group("@シオリ 調査", "old")
        self.assertIsNone(self.router.active)
        await self.group("＠すず、登録資料を調査")
        await asyncio.wait_for(self.router.active.task, 4)
        self.assertIn("スズ（調査）", self.chat.notices[0][1])
        self.assertEqual(self.db.latest(self.scope).state, "DONE")
        self.clean_room()

    async def test_unknown_person_in_team_dm_never_starts_a_write(self):
        await self.dm("@シオリ @部外者 変更して", "x", "x")
        self.assertIsNone(self.router.active)
        self.model.propose.assert_not_called()
        self.browser.ask.assert_not_called()

    async def test_question_goes_only_to_one_member_once(self):
        speaker = self.enable_speakers()
        speaker.answer = AsyncMock()
        await self.group("!ask @タクミ 何を頼める？")
        await self.group("!ask @タクミ 何を頼める？")
        await self.group("!ask @dev.jun !approve bbbbaaaa", pid="h" * 26)
        self.chat.valid = False
        await self.group("!ask @dev.jun 何を頼める？", pid="j" * 26)
        speaker.answer.assert_awaited_once_with("Dev", C, R)
        self.assertFalse(self.router.active or self.chat.notices or self.chat.private)

    async def test_desk_does_not_cross_rooms_or_start_a_job(self):
        self.enable_speakers()
        self.office.bind(self.scope, D, P)
        await self.group("!identity bind research shiori")
        self.assertFalse(self.chat.private or self.chat.notices)
        await self.dm("!identity bind research shiori", "1" * 26)
        await self.dm("!identity show", "2" * 26)
        self.assertIn("shiori", self.chat.private[-1][2])
        await self.dm("!identity show", "3" * 26, root="3" * 26)
        self.assertIn("未登録", self.chat.private[-1][2])
        self.chat.valid = False
        await self.dm("!memory add research sample private", "4" * 26)
        self.assertNotIn("private", self.chat.private[-1][2])
        self.assertFalse(self.router.active or self.chat.notices)
        self.model.propose.assert_not_called()

    async def test_private_tools_are_scoped_and_replay_safe(self):
        for i, key in enumerate(("!desk", "!tools", "!rule", "!skill", "!usage")):
            pid = str(i) * 26
            await self.dm(key, pid, root=pid)
            await self.dm(key, pid, root=pid)
            self.assertEqual(len(self.chat.private), i + 1)
            self.assertEqual(self.chat.private[-1][:2], (D, pid))
            self.assertNotIn("新規 DM に依頼", self.chat.private[-1][2])
        self.model.propose.assert_not_called()

    async def test_real_aliases_in_members_and_assignment(self):
        speakers = self.enable_speakers()
        await self.group("!members", "roster")
        self.assertIn("anne_lab", self.chat.notices[-1][1])
        await self.group("@unassigned 資料を調査", "somebody")
        self.assertIsNone(self.router.active)
        await self.group("＠ANNE_LAB 資料を調査")
        await asyncio.wait_for(self.router.active.task, 4)
        speakers.announce.assert_awaited_once_with(C, R, "Research")
        self.assertIn("private research", self.chat.private[-1][-1])
        self.assertIn("完了", self.chat.notices[-1][1])
        self.model.propose.assert_not_called()
        self.clean_room()

    async def test_missing_speaker_never_sends_private_work_to_room(self):
        speakers = self.enable_speakers()
        speakers.announce.side_effect = RuntimeError("synthetic private token")
        await self.group("@dev.jun 調査して")
        await asyncio.wait_for(self.router.active.task, 4)
        speakers.announce.assert_awaited_once_with(C, R, "Research")
        self.assertEqual(self.db.latest(self.scope).state, "FAILED")
        self.browser.ask.assert_not_called()
        self.model.propose.assert_not_called()
        self.assertNotIn("private token", str(self.chat.private))
        self.clean_room()

    async def test_case_shortcut_and_wrong_thread_recovery(self):
        await self.group("@all 修正依頼")
        token = await self.ticket()
        case = re.search(r"G-[0-9A-F]{4}-[0-9A-F]{4}", self.chat.parent)
        self.assertIsNotNone(case)
        self.assertIn("修正と検査", self.chat.parent)
        self.assertEqual(self.chat.origin, (C, R))
        for action in ("approval", "status"):
            if action == "status":
                await self.group("!status", "room-check")
            note = self.chat.notices[-1][1]
            self.assertIn(case[0], note)
            self.assertIn("リン（受付）", note)
            self.assertIn("依頼主", note)
            self.assertTrue(self.chat.owner_entry)
            self.assertEqual(self.chat.room_state, "WAITING")
            self.assertEqual(self.chat.people.Coordinator, "リン")
            self.assertNotIn(P, note)
            self.assertNotIn(D, note)
        await self.dm("!approve " + token, "wrong-place", M)
        recovery = self.chat.private.pop()[-1]
        self.assertIn(case[0], recovery)
        self.assertIn("返信", recovery)
        self.assertNotIn(token, recovery)
        self.assertEqual(self.db.latest(self.scope).state, "WAITING")
        await self.dm("!stop", "stop")

    async def test_review_and_record_in_dedicated_dm_only(self):
        source = """from pathlib import Path
Path('settings.json').write_bytes(b'{"login_timeout_seconds":30}')"""
        self.model.propose.side_effect = [
            Proposal("設定を修正", source),
            Proposal("待機時間を変更", None),
        ]
        execute_dev = self.host.execute

        async def with_qa_double(request, seconds):
            if not request.readonly:
                return await execute_dev(request, seconds)
            self.assertEqual(
                json.loads((request.workspace / "settings.json").read_bytes()),
                {"login_timeout_seconds": 30},
            )
            self.assertEqual(request.code, json.loads(self.team[1].read_bytes())["LOGIN_TIMEOUT"])
            return Result("DONE")

        self.host.execute = with_qa_double
        await self.group("@all 待機時間を変更")
        task = self.router.active.task
        for step in ("dev", "qa"):
            await self.dm("!approve " + await self.ticket(), step)
        await asyncio.wait_for(task, 8)
        job = self.db.latest(self.scope)
        self.assertEqual(job.state, "DONE")
        _, ref, qa = self.db.artifacts(job.job_id)
        self.assertIn("未反映", self.chat.notices[-1][-1])
        self.assertIn("!review", self.chat.private[-1][-1])
        count = len(self.chat.notices), len(self.chat.private)
        await self.group("!review", "public-read")
        await self.group("!adopt " + ref, "public-vote")
        self.assertEqual(count, (len(self.chat.notices), len(self.chat.private)))
        await self.dm("!review", "wrong-review", M)
        self.assertNotIn(ref, self.chat.private.pop()[-1])
        await self.dm("!review", "review")
        reply = self.chat.private[-1][-1]
        self.assertRegex(reply, r"採用　!adopt R-[0-9A-F]{4}-[0-9A-F]{4}\n")
        ticket = re.search(r"採用　!adopt (R-[0-9A-F]{4}-[0-9A-F]{4})\n", reply)[1]
        self.assertNotIn("!adopt " + ref, reply)
        for fragment in (
            '+{"login_timeout_seconds":30}',
            "QA 合格 " + qa,
            "提出版 " + ref,
            "!adopt " + ticket,
            "!revise " + ticket,
            "!decline " + ticket,
        ):
            self.assertIn(fragment, reply)
        await self.dm("!review 2", "missing-page")
        self.assertIn("ページ", self.chat.private[-1][-1])
        await self.dm("!adopt P" + "0" * 63, "wrong-version")
        self.assertIn("提出版", self.chat.private[-1][-1])
        await self.dm("!adopt " + ticket, "adopt")
        self.assertIn("提出版 " + ref, self.chat.private[-1][-1])
        self.assertIn("採用を記録", self.chat.private[-1][-1])
        self.assertIn("未反映", self.chat.private[-1][-1])
        self.start()
        await self.dm("!status", "read-after-start")
        self.assertIn("判断　採用", self.chat.private[-1][-1])
        await self.dm("!revise " + ref, "override")
        self.assertIn("変更できません", self.chat.private[-1][-1])
        self.assertEqual(self.db.latest(self.scope).job_id, job.job_id)
        self.assertEqual(self.model.propose.await_count, 2)
        self.assertEqual(
            (self.cfg.workspace / "settings.json").read_bytes(), b'{"login_timeout_seconds":1}'
        )
        self.assertNotIn(ref, str(self.chat.notices))
        self.clean_room()

    async def test_group_commands_and_rejection(self):
        await self.group("雑談", "general", "general")
        self.assertIsNone(self.router.active)
        self.assertFalse(self.chat.notices)
        await self.group("@all 修正依頼")
        task = self.router.active.task
        token = await self.ticket()
        self.assertEqual(self.db.latest(self.scope).state, "WAITING")
        self.assertIn("タクミ", self.chat.notices[-1][1])
        self.assertIn("承認待ち", self.chat.notices[-1][1])
        await self.group("!approve " + token, "wrong")
        await self.dm("!approve " + token, "cross", M)
        self.chat.private.clear()
        self.assertEqual(self.db.latest(self.scope).state, "WAITING")
        await self.group("!status", "status")
        self.assertIn("承認待ち", self.chat.notices[-1][1])
        await self.dm("!reject " + token, "reject")
        await asyncio.wait_for(task, 5)
        self.assertEqual(self.db.latest(self.scope).state, "FAILED")
        self.clean_room()
        self.assertNotIn(token, str(self.chat.notices))
        await self.group("@all 修正依頼")
        self.assertIsNone(self.router.active)
        self.start()
        await self.dm("!status", "query")
        self.assertIn("FAILED", self.chat.private[-1][2])
        self.assertIn((D, P), self.chat.topics)

    async def test_research_private_and_room_pause(self):
        await self.group("!pause", "pause")
        await self.group("@Research 資料を調査", "held")
        self.browser.ask.assert_not_awaited()
        await self.group("!resume", "resume")
        await self.group("@Research 資料を調査")
        await asyncio.wait_for(self.router.active.task, 5)
        self.assertIn("private research", self.chat.private[-1][-1])
        self.assertIn("完了", self.chat.notices[-1][1])
        self.model.propose.assert_not_called()
        self.clean_room()

    async def test_membership_change_blocks_pending_execution(self):
        await self.group("@labrobot 修正依頼")
        ticket = await self.ticket()
        run = self.router.active
        self.chat.valid = False
        await self.dm("!approve " + ticket, "revoked")
        self.assertNotEqual(self.db.latest(self.scope).state, "RUNNING")
        await self.dm("!stop", "stop")
        await asyncio.wait_for(asyncio.gather(run.task, return_exceptions=True), 4)
        self.assertEqual(self.db.latest(self.scope).state, "CANCELLED")
        self.clean_room()

    async def test_private_delivery_is_required_before_work(self):
        self.chat.available = False
        await self.group("@all 作業依頼")
        await asyncio.wait_for(self.router.active.task, 4)
        self.assertEqual(self.db.latest(self.scope).state, "FAILED")
        self.model.propose.assert_not_called()
        self.browser.ask.assert_not_called()
        self.clean_room()

    async def test_qa_never_uses_live_tree_or_model(self):
        await self.group("@QA 基準版を検査")
        run = self.router.active
        t = await self.ticket()
        req = run.pending.request
        self.assertTrue(req.readonly)
        self.assertIn("ミオ", self.chat.notices[-1][1])
        self.assertIn("承認待ち", self.chat.notices[-1][1])
        self.assertNotEqual(self.cfg.workspace, req.workspace)
        self.model.propose.assert_not_called()
        self.browser.ask.assert_not_called()
        await self.dm("!reject " + t, "reject")
        await asyncio.wait_for(run.task, 3)
        self.clean_room()

    async def test_qa_approves_only_registered_program_and_uses_committed_snapshot(self):
        (self.cfg.workspace / "settings.json").write_text("uncommitted")
        self.host.execute = AsyncMock(return_value=Result("DONE"))
        await self.group("@QA 自由な命令に変えず検査してください")
        run = self.router.active
        ticket = await self.ticket()
        req = run.pending.request
        self.assertTrue(req.readonly)
        self.assertEqual(
            (req.workspace / "settings.json").read_bytes(), b'{"login_timeout_seconds":1}'
        )
        self.assertEqual(req.code, json.loads(self.team[1].read_bytes())["LOGIN_TIMEOUT"])
        await self.dm("!approve " + ticket, "ok")
        await asyncio.wait_for(run.task, 5)
        self.host.execute.assert_awaited_once()
        self.assertEqual(self.db.latest(self.scope).state, "DONE")
        self.assertIn("LOGIN_TIMEOUT", self.chat.private[-1][2])
        self.clean_room()

    async def test_invalid_after_vote_blocks_host_before_start(self):
        self.host.execute = AsyncMock()
        await self.group("@Dev 提案")
        run = self.router.active
        token = await self.ticket()
        self.chat.validate_room = AsyncMock(side_effect=[True, False])
        await self.dm("!approve " + token, "ok")
        await asyncio.wait_for(run.task, 5)
        self.host.execute.assert_not_awaited()
        self.assertEqual(self.db.latest(self.scope).state, "FAILED")
        self.clean_room()

    async def test_dm_topic_cannot_invoke_management_or_assign_work(self):
        self.office.bind(self.scope, D, P)
        self.chat.trust_topic(D, P)
        for i, cmd in enumerate(
            ("ghostco ghost memory", "!profile work", "みんな、対応", "!team go")
        ):
            await self.dm(cmd, "other" + str(i))
        self.assertIsNone(self.router.active)
        self.assertIsNone(self.db.latest(self.scope))
        self.model.propose.assert_not_awaited()
        self.browser.select.assert_not_called()
        self.assertEqual(len(self.chat.private), 4)
        self.clean_room()

    async def test_pause_blocks_new_work_and_stop_is_scoped(self):
        await self.group("@all 提案")
        run = self.router.active
        await self.ticket()
        await self.group("!pause", "pause")
        await self.group("!stop", "other_stop", M)
        self.assertEqual(self.db.latest(self.scope).state, "WAITING")
        await self.group("!stop", "stop")
        self.assertEqual(self.db.latest(self.scope).state, "CANCELLED")
        self.assertTrue(run.task.done())
        await self.group("指示：再依頼", "unstarted")
        self.assertIsNone(self.router.active)
        await self.group("!resume", "resume")
        await self.group("指示：再依頼", "unstarted")
        self.assertIsNone(self.router.active)
        self.clean_room()

    async def test_ambiguous_or_plain_group_chat_never_starts_work(self):
        for i, cmd in enumerate(("作業依頼", "!members", "@Research @QA 指示", "!help")):
            await self.group(cmd, "info" + str(i))
        self.assertIsNone(self.router.active)
        self.assertEqual(len(self.chat.notices), 3)
        self.assertFalse(self.chat.private)
        self.assertFalse(self.chat.topics)
        self.clean_room()
