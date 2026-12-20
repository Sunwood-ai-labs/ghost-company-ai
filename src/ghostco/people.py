"""Owner DM commands for local references and opt-in, scoped notes."""

import argparse
import re
import secrets
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .upstream import _identifier

_ROLES = ("research", "dev", "qa")
_HELP = (
    "担当は research / dev / qa。例：!identity bind research shiori、!identity show、"
    "!identity migrate research shiori2、!identity unbind research。"
    "移行・改名(rename)・複製への切替(copy)・解除で旧記憶と許可を削除します。"
)
_NOTES = (
    "例：!memory add research post-42 結論を先に書く、!memory list research。"
    "個別操作は !memory show research ID で出典と本文を確認し、"
    "show を allow（許可）・revoke（取消）・delete（削除）に変更します。"
)
_WHERE = "site=? AND owner=? AND room=?"


@contextmanager
def _store(home):
    folder = home.resolve() / "data"
    path = folder / "people.sqlite3"
    folder.mkdir(mode=0o700, exist_ok=True)
    if path.resolve() != path or path.is_symlink() or folder.is_symlink():
        raise OSError("unsafe storage")
    if not path.exists():
        path.touch(mode=0o600)
    if not path.is_file() or path.stat().st_nlink != 1:
        raise OSError("unsafe database")
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS bindings(
            id INTEGER PRIMARY KEY, site TEXT NOT NULL, owner TEXT NOT NULL,
            room TEXT NOT NULL, role TEXT NOT NULL, actor TEXT NOT NULL,
            persona TEXT NOT NULL COLLATE NOCASE, stale INTEGER NOT NULL DEFAULT 0,
            UNIQUE(site, owner, room, role), UNIQUE(site, owner, room, actor),
            UNIQUE(site, owner, room, persona))""")
        db.execute("""CREATE TABLE IF NOT EXISTS notes(
            token TEXT PRIMARY KEY NOT NULL,
            binding INTEGER NOT NULL REFERENCES bindings(id) ON DELETE CASCADE,
            source TEXT NOT NULL, body TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'pending'
                CHECK(state IN ('pending','seen','allowed')))""")
        yield db


def _valid(*values):
    return all(
        isinstance(v, str)
        and 0 < len(v) <= 512
        and v.isprintable()
        and not any(c.isspace() for c in v)
        for v in values
    )


def remember(
    home: Path, site: str, owner: str, room: str, role: str, actor: str, memory_id: str
) -> str:
    """Read again at point of use with the current authenticated actor. Empty denies."""
    if role not in _ROLES or not _valid(site, owner, room, actor, memory_id) or actor == owner:
        return ""
    try:
        with _store(home) as db:
            row = db.execute(
                f"""SELECT body FROM notes JOIN bindings ON binding=bindings.id
                    WHERE {_WHERE} AND role=? AND actor=? AND stale=0
                    AND token=? AND state='allowed'""",
                (site, owner, room, role, actor, memory_id),
            ).fetchone()
            return row["body"] if row else ""
    except (OSError, sqlite3.Error):
        return ""


def _identity(db, scope, actors, rows, parts):
    if parts in ([], ["show"], ["list"]) or (
        len(parts) == 2 and parts[0] == "show" and parts[1] in _ROLES
    ):
        lines = [
            f"{role} / Bot {row['actor']} / 人格 {row['persona']}"
            + (f"（Bot変更を検出。現在 {actors[role]}。移行が必要です）" if row["stale"] else "")
            for role, row in rows.items()
            if len(parts) < 2 or role == parts[1]
        ]
        return "\n".join(lines) or "未登録です。" + _HELP
    if len(parts) < 2 or parts[1] not in _ROLES:
        return _HELP
    op, role, *args = parts
    old = rows.get(role)
    if op == "unbind" and not args and old:
        db.execute("DELETE FROM bindings WHERE id=?", (old["id"],))
        return f"{role} の紐付けと記憶を削除しました。"
    if len(args) != 1 or op not in ("bind", "migrate", "rename", "copy"):
        return _HELP
    if (op == "bind") != (old is None):
        return "現在の紐付けを確認してください。" + _HELP
    try:
        persona = _identifier(args[0])
    except argparse.ArgumentTypeError:
        return "人格IDが不正です。" + _HELP
    if any(
        other != role
        and (row["persona"].lower() == persona.lower() or row["actor"] == actors[role])
        for other, row in rows.items()
    ):
        return "同じ人格またはBotが登録済みです。!identity show で確認してください。"
    if old:
        db.execute("DELETE FROM bindings WHERE id=?", (old["id"],))
    db.execute(
        "INSERT INTO bindings(site,owner,room,role,actor,persona) VALUES(?,?,?,?,?,?)",
        (*scope, role, actors[role], persona),
    )
    return f"{role} / Bot {actors[role]} / 人格 {persona} を登録しました。記憶は空です。"


def _memory(db, rows, text):
    parts = text.split(maxsplit=4)
    if len(parts) < 3:
        return _NOTES
    _, op, role, *args = parts
    row = rows.get(role)
    if not row or row["stale"]:
        return "有効な紐付けがありません。!identity show で確認してください。"
    binding = row["id"]
    if op == "add" and len(args) == 2:
        source, body = args
        if len(source) > 160 or len(body) > 1000:
            return "出典は160文字、本文は1000文字以内です。"
        token = secrets.token_hex(16)
        db.execute(
            "INSERT INTO notes(token,binding,source,body) VALUES(?,?,?,?)",
            (token, binding, source, body),
        )
        return f"未許可で保存しました。確認は !memory show {role} {token}"
    if op == "list" and not args:
        notes = db.execute(
            "SELECT token,state FROM notes WHERE binding=? ORDER BY rowid DESC", (binding,)
        )
        return "\n".join(f"{n['token']} {n['state']}" for n in notes) or "記憶はありません。"
    if len(args) != 1 or not re.fullmatch("[0-9a-f]{32}", args[0]):
        return _NOTES
    key = (binding, args[0])
    note = db.execute("SELECT * FROM notes WHERE binding=? AND token=?", key).fetchone()
    if not note:
        return "この担当の記憶が見つかりません。"
    if op == "delete":
        db.execute("DELETE FROM notes WHERE binding=? AND token=?", key)
        return "削除しました。"
    if op == "show":
        state = "allowed" if note["state"] == "allowed" else "seen"
        reply = (
            f"{role} / {row['persona']} / {state}\n出典：{note['source']}\n"
            f"本文：{note['body']}\n再利用の許可は !memory allow {role} {args[0]}"
        )
    elif op == "allow":
        if note["state"] == "pending":
            return f"先に !memory show {role} {args[0]} で確認してください。"
        state, reply = "allowed", "この記憶の再利用を許可しました。"
    elif op == "revoke":
        state, reply = "pending", "再利用の許可を取り消しました。"
    else:
        return _NOTES
    db.execute("UPDATE notes SET state=? WHERE binding=? AND token=?", (state, *key))
    return reply


def handle(home: Path, site: str, owner: str, room: str, text: str, actors: dict[str, str]) -> str:
    """Called only by the router after it verifies the owner DM and original room."""
    scope = (site, owner, room)
    if not isinstance(text, str) or not text.isprintable() or len(text) > 1400:
        return "コマンドは1行で指定してください。"
    if not isinstance(actors, dict) or not _valid(*scope):
        return "本人と社員を確認できません。"
    actors = {r: actors.get(r, "") for r in _ROLES}
    if not _valid(*actors.values()) or len({owner, *actors.values()}) != 4:
        return "本人と社員を確認できません。"
    parts = text.split()
    if not parts or parts[0] not in ("!identity", "!memory"):
        return _HELP + "\n" + _NOTES
    try:
        with _store(home) as db:
            for role, actor in actors.items():
                db.execute(
                    f"UPDATE bindings SET stale=1 WHERE {_WHERE} AND role=? AND actor<>?",
                    (*scope, role, actor),
                )
            rows = {
                r["role"]: r
                for r in db.execute(f"SELECT * FROM bindings WHERE {_WHERE} ORDER BY role", scope)
            }
            if parts[0] == "!identity":
                return _identity(db, scope, actors, rows, parts[1:])
            return _memory(db, rows, text)
    except sqlite3.IntegrityError:
        return "同じ人格またはBotが登録済みです。!identity show で確認してください。"
    except (OSError, sqlite3.Error):
        return "記憶の保存先を確認できません。"
