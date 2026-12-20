import sqlite3

import pytest

from ghostco.skillbook import handle


@pytest.fixture
def send(tmp_path):
    def call(command, site="site", owner="alice", room="dm"):
        return handle(tmp_path, site, owner, room, "!skill " + command)

    return call


def review(send):
    return send("show Dev check").split("!skill approve ")[1].splitlines()[0]


def setup_skill(send):
    send("trust manual")
    send("add Dev check manual 入力を確認")
    approval = review(send)
    assert "承認済み" in send("approve " + approval)
    return approval


def test_consent_and_revision(send):
    assert "信頼" in send("add Dev check manual 初稿")
    assert "未承認" in send("draft Dev check")
    assert "信頼" in send("approve Dev check 1 deadbeef")
    send("trust manual")
    first = review(send)
    assert "未承認" in send("draft Dev check")
    assert "承認済み" in send("approve " + first)
    assert "初稿" in send("draft Dev check")
    assert "未承認" in send("edit Dev check manual 改訂\n二行目")
    assert "再確認" in send("approve " + first)
    diff = send("diff Dev check 1 2")
    assert "-初稿" in diff and "+改訂" in diff and "+二行目" in diff
    assert "初稿" in send("show Dev check 1")
    assert "v2" in send("history Dev check")
    assert "未承認" in send("rollback Dev check 1")
    assert "v3" in send("show Dev check")
    assert "再確認" in send("approve " + first)
    send("approve " + review(send))
    assert "初稿" in send("draft Dev check")


def test_revoke_archive_and_delete(send):
    first = setup_skill(send)
    send("revoke manual")
    send("trust manual")
    assert "未承認" in send("draft Dev check")
    send("approve " + review(send))
    send("archive Dev check")
    assert "アーカイブ" in send("draft Dev check")
    assert "アーカイブ" in send("approve " + first)
    assert "未承認" in send("restore Dev check")
    assert "削除" in send("delete Dev check")
    assert "v1" in send("history Dev check")
    send("archive Dev check")
    send("delete Dev check CONFIRM")
    assert "ありません" in send("history Dev check")
    send("add Dev check manual 入力を確認")
    assert "再確認" in send("approve " + first)


def test_isolation(send):
    setup_skill(send)
    for other in ({"site": "other"}, {"owner": "bob"}, {"room": "other"}):
        assert "ありません" in send("draft Dev check", **other)
        assert "manual" not in send("sources", **other)
        send("revoke manual", **other)
    assert "入力を確認" in send("draft Dev check")
    assert "ありません" in send("draft QA check")
    send("add QA check manual 別の本文")
    assert "未承認" in send("draft QA check")
    assert "入力を確認" in send("draft Dev check")


def test_tampering_and_recovery(send, tmp_path):
    setup_skill(send)
    send("edit Dev check manual 第2稿")
    send("approve " + review(send))
    with sqlite3.connect(tmp_path / "skillbook.sqlite3") as db:
        db.execute("UPDATE revisions SET body='改変' WHERE version=2")
        db.commit()
        assert "不一致" in send("draft Dev check")
        assert "改変" not in send("show Dev check")
        assert "不一致" in send("rollback Dev check 2")
        db.execute("UPDATE revisions SET body='第2稿' WHERE version=2")
        db.commit()
        assert "未承認" in send("draft Dev check")
        db.execute("UPDATE revisions SET source='fake' WHERE version=2")
        db.commit()
        assert "不一致" in send("show Dev check")
    assert "未承認" in send("rollback Dev check 1")
    send("approve " + review(send))
    assert "入力を確認" in send("draft Dev check")


def test_input_is_data(send, tmp_path):
    (tmp_path / "private").write_text("never echo")
    assert "使い方" in send("trust ../private")
    assert "使い方" in send("add Dev check https://example.org hi")
    send("trust manual")
    send("add Dev check manual ../private\n!skill revoke manual")
    assert "never echo" not in send("show Dev check")
    assert "manual" in send("sources")
    assert "未承認" in send("draft Dev check")
    assert "使い方" in send("edit Dev check manual " + "a" * 2001)


def test_source_change_and_approval_binding(send):
    setup_skill(send)
    send("edit Dev check other 入力を確認")
    assert "未信頼" in send("list Dev")
    assert "-出典 manual" in send("diff Dev check 1 2")
    assert "+出典 other" in send("diff Dev check 1 2")
    send("trust other")
    current = review(send)
    assert "再確認" in send("approve " + current[:-1] + "x")
    assert "未承認" in send("draft Dev check")
    send("approve " + current)
    send("revoke manual")
    assert "承認済み" in send("draft Dev check")
    send("revoke other")
    assert "未承認" in send("draft Dev check")


def test_scoped_listing_and_missing_identity(send):
    assert "本人DM" in send("trust manual", owner="")
    assert "本人DM" in send("trust manual", site="")
    assert "本人DM" in send("trust manual", room="")
    send("add Research ref report 資料を確認")
    assert "ref" not in send("list QA")
    assert "ref" in send("list Research")
    assert "未信頼" in send("list")
    assert "ありません" in send("history Research ref 2")
    assert "ありません" in send("list Research 2")


def test_unreadable_database_fails_closed(send, tmp_path):
    path = tmp_path / "skillbook.sqlite3"
    path.write_bytes(b"not a database")
    assert "保存内容" in send("trust manual")
    assert path.read_bytes() == b"not a database"
