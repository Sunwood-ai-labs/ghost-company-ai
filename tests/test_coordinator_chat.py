"""Owner-addressed conversation in an office with team execution enabled."""

import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest

from ghostco import briefs, harnesses
from ghostco.config import Settings
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Mattermost, Post
from ghostco.model import Proposal
from ghostco.names import Names
from ghostco.router import Router


@pytest.fixture
def inbox(tmp_path):
    cfg = Settings(tmp_path / "home", tmp_path / "work", "site", "owner", "")
    cfg.workspace.mkdir()
    db = Ledger(cfg.ledger)
    agent = AsyncMock()
    agent.propose.return_value = Proposal("10:30")
    dm = Mock(spec=Mattermost, send=AsyncMock(), bot_name="office")
    router = Router(
        cfg, db, Mock(), agent, dm, browser=Mock(), team=(tmp_path / "roster", tmp_path / "checks")
    )

    async def send(post, text, parent=None):
        async with asyncio.timeout(4):
            await router.handle(Post(post, "dm", parent or post, text))
            if router.active:
                await router.active.task
        return db.latest(Scope("site", "owner", "dm", parent or post))

    with patch("ghostco.workflow.run_team", return_value=("FAILED", "team")) as team:
        yield router, send, team
    asyncio.run(router.close())


@pytest.mark.parametrize(
    "query",
    [
        "リン、月曜10時から30分の打合せは何時に終わる？ 予定登録や連絡は不要です。",
        "リンだけに相談。月曜10時から30分の打合せの終了時刻を教えて。",
        "りん、何時？",
        "Rin, when will it end?",
        "rin: What time is the meeting?",
    ],
)
def test_personal_question_and_follow_up_use_one_role(inbox, query):
    router, send, team = inbox

    async def exercise():
        job = await send("root", query)
        assert job.state == "DONE"
        team.assert_not_called()
        assert router.transport.send.await_count == 1
        assert router.transport.send.await_args.kwargs["report"] == "10:30"
        assert router.model.propose.await_args.kwargs["report"] is True
        assert [r["role"] for r in router.ledger.call_history(job.job_id)[1]] == ["single"]
        await send("more", "さらに15分後は？", "root")
        turns = router.model.propose.await_args.args[1]
        assert [turn["role"] for turn in turns] == ["user", "assistant", "user"]
        assert "10:30" in turns[1]["content"]
        await send("more", "さらに15分後は？", "root")
        assert router.model.propose.await_count == 2
        await send("fresh", "Rin, give a new answer.")
        assert len(router.model.propose.await_args.args[1]) == 1
        assert not router.browser.mock_calls and not router.host.mock_calls
        team.assert_not_called()

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "text",
    ["午前中にリン、タクミが参加します", "リンゴの調査", "Ring the bell", "単体テストの修正を頼む"],
)
def test_normal_requests_keep_team_routing(inbox, text):
    router, send, team = inbox
    asyncio.run(send("request", text))
    team.assert_awaited_once()
    router.model.propose.assert_not_awaited()


def test_chat_cannot_become_an_execution_request(inbox):
    router, send, team = inbox
    router.model.propose.return_value = Proposal("run", "print(22)")
    assert asyncio.run(send("in", "リン、計算して")).state == "FAILED"
    assert not router.host.mock_calls and not router.browser.mock_calls
    team.assert_not_called()
    assert all(not row.kwargs.get("approval") for row in router.transport.send.await_args_list)


def test_custom_name_in_hints_and_routing(inbox):
    router, send, team = inbox
    router.names = Names(Coordinator="サクラ")
    hint = briefs.saved("サクラ", "single", "local", "my-model", ("", ""))
    assert "サクラ、" in hint.ja and "サクラ," in hint.en
    assert asyncio.run(send("test", "サクラ、計算だけでお願いします。")).state == "DONE"
    team.assert_not_called()
    asyncio.run(send("previous", "リン、元の名前"))
    team.assert_awaited_once()


def test_chat_keeps_initial_connection_and_does_not_share_with_team(inbox):
    router, send, team = inbox
    home = router.settings.home
    harnesses.install(
        home,
        {
            "version": 1,
            "instances": {"primary": "opencode/first", "other": "opencode/second"},
            "default": "primary",
            "roles": {},
        },
    )
    router.harnesses = harnesses.Registry.load(home)
    observed = []

    def invoke(registry, role):
        observed.append((role, registry.label(role)))
        return router.model

    async def scenario():
        await send("root", "Rin, compare days")
        await send("update", "!models set single other")
        await send("same", "Tomorrow?", "root")
        await send("new", "Rin, how about the weekend?")

    with patch.object(harnesses.Registry, "client", invoke):
        asyncio.run(scenario())
    team.assert_not_called()
    assert observed == [
        ("single", "opencode/first"),
        ("single", "opencode/first"),
        ("single", "opencode/second"),
    ]


def test_schedule_conflict_cannot_reach_dm_or_poison_the_next_turn(inbox):
    router, send, team = inbox
    query = (
        "リン、24台必要で確認済みは20台。予備は最大4台で検査開始も設営完了も最短10:15です。"
        "10時開場と社外案内の可否について、助言だけお願いします。"
    )
    wrong = "10時開場は可能です。設営は10:15までに完了させ、社外案内は可とします。"
    router.model.propose.side_effect = [Proposal(wrong), Proposal("確認が必要です。")]

    async def exercise():
        job = await send("decision", query)
        assert job.state == "DONE"
        assert router.model.propose.await_count == 1
        brief = router.transport.send.await_args.kwargs["report"]
        assert "見送り" in brief and "社外案内" in brief and "保留" in brief
        assert all(word in brief for word in ("10:00", "10:15", "24台", "20台", "4台"))
        assert "10時開場は可能" not in brief
        await send("follow", "予備の扱いは？", "decision")
        saved = router.model.propose.await_args.args[1][1]["content"]
        assert "見送り" in saved and wrong not in saved
        assert all(
            not call.kwargs.get("approval") for call in router.transport.send.await_args_list
        )
        assert not router.host.mock_calls and not router.browser.mock_calls
        team.assert_not_called()
        assert router.model.propose.await_count == 2

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("text", "expect"),
    [
        ("リン、開場は14:00。準備完了は最短14:25。間に合いますか？", "14:25"),
        ("Rin, setup finishes at 15:20. Can we open at 15:00?", "15:20"),
        ("リン、明日の10時開場は可能？今日の設営完了は最短17:00です。", "日付"),
    ],
)
def test_decision_time_boundaries(inbox, text, expect):
    router, send, _ = inbox
    router.model.propose.return_value = Proposal("GO")
    asyncio.run(send("query", text))
    brief = router.transport.send.await_args.kwargs["report"]
    assert expect in brief and "GO" not in brief
