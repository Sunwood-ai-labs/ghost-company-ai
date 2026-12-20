"""Fail the disposable DM lab if any unrelated output or duplicate execution slips in."""

import os
import sqlite3
from contextlib import closing
from unittest.mock import patch

import httpx
import pytest

from tools.lab_dm_only import Session, check_records, check_replies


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


def test_docker_mount_writable_without_exposing_ledger(tmp_path):
    from tools.lab_dm_only import prepare_workspace

    if os.name == "posix":
        work = prepare_workspace(tmp_path)
        assert work.stat().st_mode & 0o003 == 0o003
        assert tmp_path.stat().st_mode & 0o007 == 0
    else:
        with patch.object(type(tmp_path), "chmod", autospec=True) as chmod:
            work = prepare_workspace(tmp_path)
            chmod.assert_called_once_with(work, 0o777)
    assert work == tmp_path / "work" and work.is_dir()
    assert not (work / "home").exists()
    with pytest.raises(FileExistsError):
        prepare_workspace(tmp_path)


def test_drop_only_the_expected_terminal_delivery():
    import asyncio
    from types import SimpleNamespace

    async def simulate():
        lab = SimpleNamespace(
            site="http://127.0.0.1:12000", owner="o" * 26, token="lab", dm="d" * 26
        )
        session = Session(lab)
        session.dm_root = "r" * 26
        try:
            for root, content, sent in (
                (session.dm_root, "```\n承認待ち　Dev", True),
                ("s" * 26, "```\nDONE　J-a", True),
                (session.dm_root, "```\nDONE　J-b", False),
                ("r" * 26, "```\nDONE　J-c", True),
            ):
                request = httpx.Request(
                    "POST",
                    lab.site + "/api/v4/posts",
                    headers={"Authorization": "Bearer lab"},
                    json={"channel_id": lab.dm, "root_id": root, "message": content},
                )
                original = request.content
                await session.drop_final_auth(request)
                assert ("authorization" in request.headers) is sent
                assert request.content == original
            assert session.dm_root is None
        finally:
            await session.close()

    asyncio.run(simulate())
