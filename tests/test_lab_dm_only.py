"""Fail the disposable DM lab if any unrelated output or duplicate execution slips in."""

import asyncio
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from ghostco.drive import Revision
from tools.lab_dm_only import SOURCE, Session, check_records, check_replies


@pytest.fixture
def evidence():
    mm = SimpleNamespace(
        dm="d" * 26,
        owner="o" * 26,
        bot="b" * 26,
        site="http://127.0.0.1:12000",
        admin="lab",
        client=None,
    )
    files = {}
    posts = []

    def add(kind, message, documents):
        refs = []
        for name, body in documents:
            data = body.encode()
            key = f"{len(files) + 1:032x}"
            item = Revision(
                key, mm.dm, "case", name, mm.bot, hashlib.sha256(data).hexdigest(), 1, len(data), 1
            )
            files[item] = data
            refs.append({"id": key, "name": name, "version": 1})
        posts.append(
            {
                "id": str(len(posts) + 1) * 26,
                "root_id": "owner-post",
                "channel_id": mm.dm,
                "user_id": mm.bot,
                "edit_at": 0,
                "delete_at": 0,
                "type": "",
                "message": message,
                "props": {"ghostco_kind": kind, "ghostco_drive": json.dumps(refs)},
            }
        )

    add(
        "approval",
        "承認待ち　Dev · 担当　作業先で実行（第1版）\n変更可能。原文と実行条件を開いてから、この返信欄で判断してください。\n期限は発行から最大300秒です。\n!approve abcdef12\n!reject abcdef12",
        [
            ("Dev.py", SOURCE),
            ("Dev-実行条件.txt", "承認待ち　Dev / 固定作業先（変更可能）\nAppend the marker once"),
        ],
    )
    add(
        "progress",
        "実行結果と変更の記録を保存しました。",
        [("実行記録.txt", "Dev　プログラムの結果 DONE\n追加 count.txt")],
    )
    add(
        "result",
        "作業が完了しました。",
        [("報告.txt", "DONE　J-" + "a" * 32 + "\nDev　recorded\n追加 count.txt")],
    )
    with patch("tools.drive_evidence.Drive") as drive:
        drive.return_value.list = AsyncMock(return_value=list(files))
        drive.return_value.read = AsyncMock(side_effect=files.__getitem__)
        yield mm, posts, files, drive.return_value.read


@pytest.mark.parametrize("delivered", [True, False])
def test_exact_owner_output(evidence, delivered):
    mm, posts, files, read = evidence
    asyncio.run(
        check_replies(mm, posts if delivered else posts[:-1], "owner-post", delivered=delivered)
    )
    assert [call.args[0] for call in read.await_args_list] == list(files)[: 4 if delivered else 3]


@pytest.mark.parametrize(
    "index,field,value",
    [
        (0, "root_id", "elsewhere"),
        (1, "channel_id", "public"),
        (2, "delete_at", 9),
        (0, "edit_at", 1),
        (0, "message", "unrelated"),
        (1, "message", "unrelated"),
        (2, "message", "unrelated"),
        (1, "message", "```leaked```"),
        (0, "user_id", "other"),
        (2, "user_id", "other"),
        (1, "file_ids", ["attachment"]),
    ],
)
def test_reject_misrouted_or_replaced_reply(evidence, index, field, value):
    mm, posts, _, _ = evidence
    posts[index][field] = value
    with pytest.raises(RuntimeError):
        asyncio.run(check_replies(mm, posts, "owner-post"))


@pytest.mark.parametrize(
    "case", ["extra", "id", "stage", "missing", "unexpected_result", "wrong_role", "wrong_vote"]
)
def test_reject_invalid_thread(evidence, case):
    mm, posts, _, _ = evidence
    if case == "extra":
        posts.append(posts[-1])
    elif case == "id":
        posts[1]["id"] = posts[0]["id"]
    elif case == "stage":
        posts[1]["props"]["ghostco_kind"] = "result"
    elif case == "missing":
        posts.pop()
    elif case == "wrong_role":
        posts[0]["message"] = posts[0]["message"].replace("Dev", "QA")
    elif case == "wrong_vote":
        posts[0]["message"] = posts[0]["message"].replace("!reject abcdef12", "!reject 12345678")
    with pytest.raises(RuntimeError):
        asyncio.run(check_replies(mm, posts, "owner-post", delivered=case != "unexpected_result"))


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("change", ["missing", "stale"])
def test_require_private_revision(evidence, index, change):
    mm, posts, _, _ = evidence
    props = posts[index]["props"]
    refs = json.loads(props.pop("ghostco_drive"))
    if change == "stale":
        refs[-1]["version"] += 1
        props["ghostco_drive"] = json.dumps(refs)
    with pytest.raises(RuntimeError):
        asyncio.run(check_replies(mm, posts, "owner-post"))


@pytest.mark.parametrize(
    "index,body", [(0, "pass"), (1, " "), (2, "Dev　プログラムの結果 FAILED"), (3, "FAILED　J-123")]
)
def test_reject_invalid_document(evidence, index, body):
    mm, posts, files, _ = evidence
    files[list(files)[index]] = body.encode()
    with pytest.raises(RuntimeError):
        asyncio.run(check_replies(mm, posts, "owner-post"))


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
    async def simulate():
        lab = SimpleNamespace(
            site="http://127.0.0.1:12000", owner="o" * 26, token="lab", dm="d" * 26
        )
        session = Session(lab)
        root = session.dm_root = "r" * 26
        done = "作業が完了しました。"
        try:
            for channel, parent, kind, content, sent in (
                (lab.dm, root, "approval", "承認待ち　Dev", True),
                (lab.dm, "s" * 26, "result", done, True),
                ("p" * 26, root, "result", done, True),
                (lab.dm, root, "progress", done, True),
                (lab.dm, root, "result", "DONE　J-b", True),
                (lab.dm, root, "result", done, False),
                (lab.dm, root, "result", done, True),
            ):
                request = httpx.Request(
                    "POST",
                    lab.site + "/api/v4/posts",
                    headers={"Authorization": "Bearer lab"},
                    json={
                        "channel_id": channel,
                        "root_id": parent,
                        "message": content,
                        "props": {"ghostco_kind": kind},
                    },
                )
                original = request.content
                await session.drop_final_auth(request)
                assert ("authorization" in request.headers) is sent
                assert request.content == original
                assert request.extensions.get("ghostco_lost_result", False) is not sent
                await session.record_rejection(
                    httpx.Response(201 if sent else 401, request=request)
                )
            assert session.dm_root is None
            assert session.failure_statuses == [401]
        finally:
            await session.close()

    asyncio.run(simulate())
