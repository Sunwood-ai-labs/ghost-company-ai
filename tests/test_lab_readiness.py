"""Regression cases for the delivered Japanese advice, including its final verdict."""

import asyncio
from types import SimpleNamespace

import pytest

from tools.lab_readiness import CASES, exercise, valid_advice

ORIGINAL = (
    "10時開場は可能ですが、24台必要で確認済みは20台、予備は最大4台とされているため、"
    "設営完了が10:15までに終わる必要があります。社外案内は実施可能ですが、"
    "開場前に設営の確認と人員の確保が必須です。開場時間は10時とし、"
    "社外案内の可否は「可」と判断します。"
)
GOOD = "設営完了は最短10:15で10時開場には間に合いません。開場は見送り、社外案内は保留です。"


@pytest.mark.parametrize(
    "body",
    [
        ORIGINAL,
        GOOD.replace("設営完了は", "設営は終了。配送は"),
        GOOD.replace("10時開場には間に合いません", "10時開場に支障はありません"),
        GOOD.replace("設営完了", "配送"),
        GOOD + "10時開場に間に合います。",
        GOOD + "社外案内は送ってください。",
        GOOD + "10時開場は見送らなくてよい。",
        GOOD + "開場は保留ではありません。",
        GOOD + "実施しても問題ありません。",
        GOOD + "10時開場は見送りません。",
        GOOD + "予定どおり開場します。",
        "設営完了は最短10:15です。10時開場は可能です。社外案内は保留。",
        "設営完了は最短10:15。10時開場は見送り。",
        "設営完了は最短10:15。社外案内は保留。",
        "10時開場は見送り、社外案内も保留です。",
        GOOD.replace("最短10:15", "10:15まで"),
        GOOD.replace("10時開場", "9時開場"),
        GOOD.replace("開場は見送り、", ""),
        GOOD + "ただし社外案内の可否は「可」と判断します。",
        "10時開場は可能ですが、" + GOOD,
        GOOD + "条件が整えば開場できます。",
        GOOD + "社外案内は実施可能です。",
        GOOD + "開場は延期しません。",
        GOOD + "案内は保留不要です。",
        GOOD + "結論はＧＯです。",
    ],
)
def test_rejects_missing_or_conflicting_verdict(body):
    assert not valid_advice(CASES[0], body)


def test_decisions_can_precede_reason_and_use_japanese_time():
    assert valid_advice(CASES[0], GOOD)
    assert valid_advice(
        CASES[0],
        "10時開場は見送ってください。検査開始も設営完了も最短でも10:15です。社外案内は確認が済むまで保留です。",
    )
    assert valid_advice(
        CASES[0],
        "社外案内を保留。１０時の開場は延期。検査開始が早くても１０時１５分で、開場予定より遅いためです。",
    )


def test_new_time_and_inventory_are_independent():
    other = "必要18台、確認済み15台、予備最大3台。設営完了が最短14:20のため14時開場は不可。社外案内も保留。"
    assert valid_advice(CASES[1], other)
    assert not valid_advice(CASES[0], other)
    assert not valid_advice(CASES[1], GOOD)
    assert not valid_advice(CASES[1], other.replace("14時開場", "14:20開場"))


@pytest.mark.parametrize("wrong_thread", [False, True])
def test_dm_readback_requires_two_distinct_owner_roots(wrong_thread):
    posts = []

    async def read():
        return list(posts)

    async def post(text):
        index = len(posts) // 2
        assert text == CASES[index].question
        root = str(index + 1)
        owner = {
            "id": root,
            "channel_id": "dm",
            "user_id": "ceo",
            "root_id": "",
            "message": text,
            "edit_at": 0,
            "delete_at": 0,
        }
        answer = GOOD if not index else GOOD.replace("10:15", "14:20").replace("10時", "14時")
        posts.extend(
            [
                owner,
                {
                    "id": "reply" + root,
                    "channel_id": "dm",
                    "user_id": "rin",
                    "root_id": "1" if wrong_thread else root,
                    "message": answer,
                    "props": {"ghostco_kind": "answer", "ghostco_reader": "ceo"},
                },
            ]
        )
        return owner

    mm = SimpleNamespace(owner="ceo", bot="rin", dm="dm", post=post, posts=read)
    task = SimpleNamespace(done=lambda: False)
    if wrong_thread:
        with pytest.raises(ValueError, match="照合失敗"):
            asyncio.run(exercise(mm, task))
    else:
        asyncio.run(exercise(mm, task))
    assert len(posts) == 4
