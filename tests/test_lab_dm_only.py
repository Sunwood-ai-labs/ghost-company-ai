"""Fail the disposable DM lab if any unrelated output or duplicate execution slips in."""

import sqlite3
from contextlib import closing

import pytest

from tools.lab_dm_only import check_records, check_replies


def replies():
    return [
        {
            "id": str(i),
            "root_id": "owner-post",
            "channel_id": "direct",
            "edit_at": 0,
            "delete_at": 0,
            "message": "```\n" + text + "\n```",
        }
        for i, text in enumerate(
            [
                "受付　C-test",
                "承認待ち　Dev\n!approve sample",
                "Dev　プログラムの結果 DONE",
                "DONE　J-123\nDev　recorded",
            ]
        )
    ]


def test_exact_owner_output():
    check_replies(replies(), "direct", "owner-post")


@pytest.mark.parametrize(
    "field,value",
    [
        ("root_id", "elsewhere"),
        ("channel_id", "public"),
        ("delete_at", 9),
        ("edit_at", 1),
        ("message", "unrelated"),
    ],
)
def test_reject_misrouted_or_replaced_reply(field, value):
    posts = replies()
    posts[0][field] = value
    with pytest.raises(RuntimeError):
        check_replies(posts, "direct", "owner-post")


def test_duplicate_replies():
    posts = replies()
    with pytest.raises(RuntimeError):
        check_replies(posts + [posts[-1]], "direct", "owner-post")


def test_counts_require_no_hidden_work(tmp_path):
    ledger = tmp_path / "ledger"
    host = tmp_path / "host"
    with closing(sqlite3.connect(ledger)) as db:
        db.executescript("CREATE TABLE jobs(state,calls); CREATE TABLE approvals(consumed);")
    with closing(sqlite3.connect(host)) as db:
        db.executescript("CREATE TABLE receipts(state);")
    check_records(ledger, host, finished=False)
    with closing(sqlite3.connect(ledger)) as db:
        db.executescript("INSERT INTO jobs VALUES('DONE',2);INSERT INTO approvals VALUES(1);")
    with pytest.raises(RuntimeError):
        check_records(ledger, host, finished=True)
    with closing(sqlite3.connect(host)) as db:
        db.executescript("INSERT INTO receipts VALUES('DONE');")
    check_records(ledger, host, finished=True)
    with closing(sqlite3.connect(host)) as db:
        db.executescript("INSERT INTO receipts VALUES('DONE');")
    with pytest.raises(RuntimeError):
        check_records(ledger, host, finished=True)
