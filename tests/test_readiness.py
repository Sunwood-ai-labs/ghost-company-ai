"""Do not turn a scheduling proposal into confirmation that a prerequisite passed."""

import pytest

from ghostco import readiness


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("準備完了は最短９時１５分です。9時の開場は可能？", ("09:00", "09:15")),
        ("12時開場に間に合う？ 設営完了は12:20の予定。", ("12:00", "12:20")),
        ("検査開始は16:30です。16時30分の出荷は可能？", ("16:30",)),
        ("検査開始は14:00、設営完了は15:30。15:00開場は可能？", ("15:30", "15:00")),
        ("Can we open at 11:05? Setup finishes at 11:50.", ("11:05", "11:50")),
        ("Inspection starts at 08:30. Can we ship at 08:00?", ("08:30", "08:00")),
        ("Can we open at 1:15 pm? Setup finishes at 1:45 pm.", ("13:15", "13:45")),
    ],
)
def test_late_prerequisite(question, expected):
    fact = readiness.assess(question)
    assert fact is not None and all(t in fact.summary() for t in expected)
    assert "GO" not in fact.summary()


@pytest.mark.parametrize(
    "question",
    [
        "9時30分から45分の設営は何時に完了？",
        "9時に設営完了。10時開場は可能？",
        "10時開場、10時30分閉場。何分間開いてる？",
        "Can we open at 10:00? Setup finishes at 09:00.",
        "Inspection starts at 12:15. The shipment already left at 11:20.",
        "10:00開場。設営完了は最短25:20。",
        "From 10:00 to 11:45, how long is my meeting?",
        "先日の議事録。10時開場、10時15分設営完了。英訳して。",
        "10時開場でよいですか？検査不要。11時から休憩。",
        "10時開場の可否は？ 10:30に来賓が到着します。",
        "10:00開場は可能？ 設営完了は最短10:65。",
        "設営完了は最短09:45です。開場は10時でいい？",
    ],
)
def test_unrelated_requests_and_earlier_times_use_ordinary_chat(question):
    assert readiness.assess(question) is None


@pytest.mark.parametrize(
    "question",
    [
        "設営完了は本日17時。翌朝9時の開場は可能？",
        "Can we open at 01:00 tomorrow? Setup finishes at 23:45 today.",
        "1月17日19時に設営完了。1月18日8時の開場は可能？",
        "Can we open at 09:00 PST? Setup finishes at 12:30 UTC.",
        "10時開場と15時開場ではどちらが可能？設営完了は最短11:00。",
    ],
)
def test_do_not_compare_clock_faces_across_days_or_time_zones(question):
    result = readiness.assess(question)
    assert result and ("日付" in result.summary() or "date" in result.summary())
    assert "見送り" not in result.summary() and "cannot" not in result.summary()


def test_two_dm_lab_examples_use_structured_facts():
    from tools.lab_readiness import CASES, valid_advice

    for case in CASES:
        facts = readiness.assess(case.question)
        assert facts and valid_advice(case, facts.summary("QA"))
        assert facts.units and facts.units[0] > facts.units[1]


def test_pending_is_not_ready():
    question = (
        "32台必要で確認済みは28台。予備は最大4台。検査開始は最短11:40。11時開場と告知は可能？"
    )
    result = readiness.assess(question)
    assert "4台" in result.summary()
    assert "合格" in result.summary() and "保留" in result.summary()
    assert "台" not in readiness.assess("11時開場できる？ 設営完了は11:40。").summary()


@pytest.mark.parametrize(
    "text",
    [
        "開場は10時でいいですか？検査は10:15開始です。24台必要で検査済みは20台です。",
        "1月18日の10時開場に間に合いますか？ 検査開始は最短10:15で24台必要、20台が確認済み。",
        "リン、10時の開場は可能？当日の検査開始は10時15分。必要な24台のうち20台は検査済みです。",
    ],
)
def test_inspection_start_is_not_a_completion_time(text):
    conflict = readiness.assess(text)
    assert conflict and not conflict.uncertain
    assert conflict.units == (24, 20)
    reply = conflict.summary("GO")
    assert "見送り" in reply and "検査開始" in reply and "合格" in reply
    assert "10:15" in reply and "10:00" in reply
    assert "条件がそろう" not in reply


def test_unrelated_start_does_not_turn_an_earlier_inspection_into_a_late_one():
    result = readiness.assess("検査完了は8時。9時開場できる？ 設営開始は最短9:20。")
    assert result and "設営開始" in result.summary() and "検査開始" not in result.summary()
