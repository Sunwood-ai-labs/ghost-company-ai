"""Owner-DM instruction drafts. No skill loading, execution or network access."""

import difflib
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

_HELP = """!skill の使い方（本人DM・下書き専用）
!skill trust 出典 / revoke 出典 / sources
!skill list [社員]
!skill add 社員 名前 出典 本文 / edit 社員 名前 出典 本文
!skill show 社員 名前 [版] / diff 社員 名前 旧版 新版
!skill approve 社員 名前 版 ハッシュ / draft 社員 名前
!skill history 社員 名前 / rollback 社員 名前 版
!skill archive 社員 名前 / restore 社員 名前 / delete 社員 名前 CONFIRM
社員は Research・Dev・QA。名前と出典は英数字・ハイフン・下線で1〜40字。
本文は1〜2000字。秘密情報は書かないでください。"""
_ID = re.compile(r"[a-zA-Z0-9_-]{1,40}")
_ROLE = ("Research", "Dev", "QA")
_BAD = "ハッシュ不一致。承認を失効しました。正常な版から rollback してください。"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    scope TEXT, source TEXT, PRIMARY KEY(scope, source)
);
CREATE TABLE IF NOT EXISTS books (
    scope TEXT, role TEXT, name TEXT, id TEXT UNIQUE, current INTEGER,
    archived INTEGER DEFAULT 0, approval TEXT,
    PRIMARY KEY(scope, role, name)
);
CREATE TABLE IF NOT EXISTS revisions (
    book TEXT, version INTEGER, source TEXT, body TEXT, digest TEXT,
    origin INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(book, version)
);
"""


def _hash(*values) -> str:
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def _number(value: str) -> int | None:
    return int(value) if re.fullmatch("[1-9][0-9]{0,8}", value) else None


def _page(lines: list[str], page: int, command: str) -> str:
    result = lines[:40]
    if len(lines) > 40:
        result.append(f"次へ　!skill {command} {page + 1}")
    return "\n".join(result) or "該当する登録はありません。"


def _run(db: sqlite3.Connection, scope: str, command: str) -> str:
    parts = command.split()
    if not parts:
        return _HELP
    op, *args = parts
    if op in ("trust", "revoke") and len(args) == 1 and _ID.fullmatch(args[0]):
        source = args[0]
        if op == "trust":
            db.execute("INSERT OR IGNORE INTO sources VALUES (?,?)", (scope, source))
            return f"出典 {source} を信頼しました。各版の承認は別途必要です。"
        db.execute("DELETE FROM sources WHERE scope=? AND source=?", (scope, source))
        db.execute(
            """UPDATE books SET approval=NULL WHERE scope=? AND EXISTS
               (SELECT 1 FROM revisions WHERE book=books.id AND version=books.current
                AND source=?)""",
            (scope, source),
        )
        return f"出典 {source} の信頼と該当する承認を撤回しました。"

    if op in ("sources", "list"):
        role = args.pop(0) if op == "list" and args and args[0] in _ROLE else None
        page = _number(args[0]) if args else 1
        if not page or len(args) > 1:
            return _HELP
        if op == "sources":
            rows = db.execute(
                "SELECT source FROM sources WHERE scope=? ORDER BY source LIMIT 41 OFFSET ?",
                (scope, (page - 1) * 40),
            )
            return _page([r[0] for r in rows], page, op)
        rows = db.execute(
            "SELECT role,name FROM books WHERE scope=? AND (? IS NULL OR role=?) ORDER BY role,name LIMIT 41 OFFSET ?",
            (scope, role, role, (page - 1) * 40),
        )
        lines = [
            _run(db, scope, f"status {r[0]} {r[1]}")
            for r in rows
            if r[0] in _ROLE and _ID.fullmatch(r[1])
        ]
        return _page(lines, page, f"list {role}" if role else op)

    if len(args) < 2 or args[0] not in _ROLE or not _ID.fullmatch(args[1]):
        return _HELP
    role, name, *rest = args
    key = (scope, role, name)
    label = f"{role} {name}"
    book = db.execute("SELECT * FROM books WHERE scope=? AND role=? AND name=?", key).fetchone()
    if op == "add" and book:
        return "登録済みです。変更には edit を使ってください。"
    if op != "add" and not book:
        return "該当する登録はありません。"
    book_id = book["id"] if book else uuid4().hex
    current = book["current"] if book else 0
    archived = bool(book and book["archived"])

    def digest(version, source, body, origin):
        return _hash(*key, book_id, version, source, body, origin)

    def valid(row):
        return row and row["digest"] == digest(
            row["version"], row["source"], row["body"], row["origin"]
        )

    def revision(version):
        return db.execute(
            "SELECT * FROM revisions WHERE book=? AND version=?", (book_id, version)
        ).fetchone()

    def trusted(source):
        return (
            db.execute(
                "SELECT 1 FROM sources WHERE scope=? AND source=?", (scope, source)
            ).fetchone()
            is not None
        )

    def append(source, body, origin=None):
        version = current + 1
        stamp = digest(version, source, body, origin)
        if not book:
            db.execute("INSERT INTO books(scope,role,name,id) VALUES (?,?,?,?)", (*key, book_id))
        db.execute(
            "INSERT INTO revisions(book,version,source,body,digest,origin) VALUES (?,?,?,?,?,?)",
            (book_id, version, source, body, stamp, origin),
        )
        db.execute("UPDATE books SET current=?,approval=NULL WHERE id=?", (version, book_id))
        trust = "信頼済み" if trusted(source) else "未信頼"
        return f"{label} v{version} 未承認　出典 {source}（{trust}）\n確認　!skill show {label}"

    head = revision(current)
    if book and not valid(head):
        db.execute("UPDATE books SET approval=NULL WHERE id=?", (book_id,))
    if op == "delete":
        if not archived or rest != ["CONFIRM"]:
            return f"削除には archive の後、!skill delete {label} CONFIRM が必要です。全版を削除します。"
        db.execute("DELETE FROM revisions WHERE book=?", (book_id,))
        db.execute("DELETE FROM books WHERE id=?", (book_id,))
        return f"{label} の全版を削除しました。"
    if op in ("archive", "restore") and not rest:
        if archived == (op == "archive"):
            return "すでにアーカイブ済みです。" if archived else "アーカイブされていません。"
        db.execute(
            "UPDATE books SET archived=?,approval=NULL WHERE id=?", (int(not archived), book_id)
        )
        return "アーカイブしました。" if not archived else "復元しました。未承認です。"
    if archived and op not in ("show", "history", "diff", "status"):
        return "アーカイブ中です。restore で復元してください。"
    if op == "history":
        page = _number(rest[0]) if rest else 1
        if not page or len(rest) > 1:
            return _HELP
        rows = db.execute(
            "SELECT * FROM revisions WHERE book=? ORDER BY version DESC LIMIT 41 OFFSET ?",
            (book_id, (page - 1) * 40),
        )
        lines = []
        for row in rows:
            info = f"出典 {row['source']} {row['digest']}" if valid(row) else "ハッシュ不一致"
            origin = f" v{row['origin']} から復帰" if valid(row) and row["origin"] else ""
            lines.append(f"v{row['version']} {row['created']} UTC {info}{origin}")
        return _page(lines, page, f"history {label}")
    if op in ("diff", "rollback") and len(rest) == (2 if op == "diff" else 1):
        rows = [revision(_number(v)) for v in rest]
        if not all(rows):
            return "指定版がありません。"
        if not all(map(valid, rows)):
            return "指定版のハッシュ不一致。この版は使用できません。"
        old = rows[0]
        if op == "rollback":
            return append(old["source"], old["body"], old["version"])
        before, after = [[f"出典 {r['source']}", *r["body"].split("\n")] for r in rows]
        return (
            "\n".join(
                difflib.unified_diff(
                    before, after, fromfile="v" + rest[0], tofile="v" + rest[1], lineterm=""
                )
            )
            or "出典と本文に差分はありません。"
        )
    if op in ("add", "edit"):
        fields = command.split(maxsplit=4)
        if len(fields) != 5 or not _ID.fullmatch(fields[3]) or len(fields[4]) > 2000:
            return _HELP
        if any(not (c.isprintable() or c in "\n\t　") for c in fields[4]):
            return _HELP
        return append(fields[3], fields[4])
    if not valid(head):
        return f"{label} {_BAD}"
    source = head["source"]
    trust = trusted(source)
    approved = trust and book["approval"] == head["digest"]
    status = "アーカイブ" if archived else "承認済み" if approved else "未承認"
    summary = f"{label} v{current} {status}　出典 {source}（{'信頼済み' if trust else '未信頼'}）"
    if op == "status" and not rest:
        return summary
    if op == "show" and len(rest) <= 1:
        row = revision(_number(rest[0])) if rest else head
        if not row:
            return "指定版がありません。"
        if not valid(row):
            return "指定版のハッシュ不一致。"
        if row["version"] != current:
            summary = f"{label} v{row['version']} 過去版　出典 {row['source']}"
        quoted = "\n".join("│ " + line for line in row["body"].split("\n"))
        result = f"{summary}\nSHA-256 {row['digest']}\n本文\n{quoted}"
        if row["version"] == current and trust and not archived and not approved:
            result += f"\n\n承認する場合　!skill approve {label} {current} {row['digest']}"
        return result
    if op == "approve" and len(rest) == 2:
        if not trust:
            return "未信頼の出典です。"
        if rest != [str(current), head["digest"]]:
            return f"版またはハッシュが異なります。!skill show {label} で再確認してください。"
        db.execute("UPDATE books SET approval=? WHERE id=?", (head["digest"], book_id))
        return f"{label} v{current} 承認済み。下書きは !skill draft {label}"
    if op == "draft" and not rest:
        return f"{summary}\n下書き（未送信）\n{head['body']}" if approved else summary
    return _HELP


def handle(home: Path, site: str, owner: str, room: str, text: str) -> str:
    """Only the router authenticates the owner and supplies the DM scope."""
    if not all(isinstance(x, str) and x.strip() for x in (site, owner, room)):
        return "本人DMを確認できません。"
    parts = text.strip().split(maxsplit=1)
    if len(parts) != 2 or parts[0] != "!skill" or len(text) > 2200:
        return _HELP
    try:
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = home / "skillbook.sqlite3"
        if path.is_symlink():
            return "保存先を確認できません。"
        with closing(sqlite3.connect(path, timeout=2)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            db.executescript(_SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            return _run(db, _hash(site, owner, room), parts[1])
    except (sqlite3.Error, OSError, UnicodeError, TypeError):
        return "スキルの保存内容を確認できません。管理者に確認してください。"
