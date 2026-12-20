from dataclasses import replace

import pytest

from ghostco.rules import HELP, Rule, evaluate, handle

AT = "2027-01-05T09:00"
RULE = Rule(AT, notify=10, retry=2, budget=500)
CREATE = f"create 朝会 at={AT} notify=10 retry=2 budget=500"


@pytest.mark.parametrize(
    "minute,expected",
    [
        ("08:49", "時刻前"),
        ("08:50", "通知候補"),
        ("08:59", "通知候補"),
        ("09:00", "新規承認"),
        ("09:01", "スキップ"),
    ],
)
def test_minute_boundaries(minute, expected):
    assert expected in evaluate(RULE, "2027-01-05T" + minute)


def test_no_execution_even_when_eligible():
    assert evaluate(RULE, AT, spent=499) == "指定時刻・未承認のため停止（新規承認が必要）"
    assert "予算上限" in evaluate(RULE, AT, spent=500)
    assert "予算上限" in evaluate(Rule(AT), AT)
    assert "時刻前" in evaluate(Rule(AT), "2027-01-05T08:59")
    assert "リトライ上限" in evaluate(RULE, AT, retries=3)
    review = replace(RULE, missed="review")
    assert evaluate(review, "2027-01-06T00:00", retries=2) == (
        "過ぎた予定を再確認・リトライ2回目・未承認のため停止（新規承認が必要）"
    )
    assert evaluate(replace(RULE, state="一時停止"), AT) == "一時停止"


def command(home, text, site="site", owner="owner", room="dm"):
    return handle(home, site, owner, room, "!rule " + text)


def test_versions_and_scope(tmp_path):
    def send(text):
        return command(tmp_path, text)

    assert "v1" in send(CREATE)
    assert "使用済み" in send(CREATE)
    for field in ("site", "owner", "room"):
        assert "見つかりません" in command(tmp_path, "history 朝会", **{field: "other"})
        assert "本人DMを確認できません" in command(tmp_path, CREATE, **{field: ""})
    assert "v2" in send("pause 朝会")
    assert "一時停止" in send("edit 朝会 budget=100")
    preview = f"preview 朝会 now={AT}"
    assert "一時停止" in send(preview)
    assert "v4" in send("resume 朝会")
    history = send("history 朝会")
    assert "未承認" in send(preview)
    assert "予算上限" in send(preview + " spent=100")
    assert "実行なし・送信なし" in send(preview)
    assert history == send("history 朝会")
    assert "取消済み" in send("cancel 朝会")
    assert "取消済み" in send(preview)
    assert "変更できません" in send("resume 朝会")
    assert "使用済み" in send(CREATE)
    lines = send("history 朝会").splitlines()[1:]
    assert [line.split()[1] for line in lines] == ["cancel", "resume", "edit", "pause", "create"]
    assert "budget=500" in lines[-1] and "budget=100" in lines[0]


@pytest.mark.parametrize(
    "bad",
    [
        "edit 朝会 notify=1441",
        "edit 朝会 retry=-1",
        "edit 朝会 retry=11",
        "edit 朝会 budget=1000001",
        "edit 朝会 missed=run",
        "edit 朝会 at=2027-02-29T00:00",
        "edit 朝会 notify=1 notify=2",
        "edit 朝会 code=exec()",
        "edit 朝会 state=有効",
        "preview 朝会",
        "preview 朝会 spent=0",
        f"preview 朝会 now={AT} approved=true",
        f"preview 朝会 now={AT} spent=-1",
        "approve 朝会",
        "run 朝会",
        "cancel 朝会 extra",
    ],
)
def test_closed_grammar(tmp_path, bad):
    command(tmp_path, CREATE)
    before = command(tmp_path, "history 朝会")
    assert HELP in command(tmp_path, bad)
    assert command(tmp_path, "history 朝会") == before


def test_preview_is_read_only(tmp_path):
    preview = f"preview 朝会 now={AT}"
    assert "見つかりません" in command(tmp_path, preview)
    assert not list(tmp_path.iterdir())
    command(tmp_path, CREATE)
    database = tmp_path / "rules.sqlite3"
    before = database.read_bytes()
    assert "新規承認" in command(tmp_path, preview)
    assert database.read_bytes() == before
