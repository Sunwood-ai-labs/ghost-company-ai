"""Explicit CEO assignments in pinned rooms. Details stay in a separate owner DM."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .ledger import Ledger, Scope
from .names import Names, reading
from .team import _unique

_ID = re.compile(r"[a-z0-9]{26}")
_MENTION = re.compile(r"^[@＠]([a-zA-Z0-9_.．-]+|全員|[ぁ-ゖァ-ヶー]{1,10})(?=$|[\s,:：、])")
_ALL = {"all", "here", "channel", "everyone", "team", "みんな", "全員"}
_DIRECT = {"research", "dev", "qa", "team"}
_CONTROLS = {"status", "stop", "pause", "resume", "members", "help"}
ROLE = {"team": "Research → Dev → QA", "research": "Research", "qa": "QA"}
LABEL = {
    "RECEIVED": "受付済み",
    "PLANNING": "作業中",
    "WAITING": "CEOの承認待ち",
    "RUNNING": "実行中",
    "DONE": "完了",
    "FAILED": "要確認",
    "CANCELLED": "中止",
    "EXPIRED": "期限または上限に到達",
    "UNKNOWN": "終了結果を確認中",
}


def help_text(names: Names) -> str:
    return f"""**{names.label("Coordinator")}　依頼の書き方**
**@all** 調査・修正・検査を依頼\n**@みんな 相談** 社員3人に意見を聞く（実行なし・社員Bot設定時）
**@{names.Research}** 登録資料を調査
**@{names.Dev}** 3人で修正と検証
**@{names.QA}** 現在の Git 基準版を検査
進捗は依頼の下の「返信」に表示します。\n依頼主は !members で担当を確認。!status で状況を確認、!stop で停止。\n承認と差分の確認は依頼主と{names.Coordinator}のDMで行います。"""


def targeted(text: str, aliases: dict[str, str]) -> tuple[str, str] | None:
    """Resolve an explicit room question without turning Dev into a team assignment."""
    parts = text.strip().split(maxsplit=1)
    if len(parts) != 2 or parts[0] != "!ask":
        return None
    token = _MENTION.match(parts[1])
    if not token:
        return None
    name = reading(token[1].lower().replace("．", "."))
    role = {"research": "Research", "dev": "Dev", "qa": "QA"}.get(aliases.get(name, ""))
    question = parts[1][token.end() :].lstrip(" \n\t\r,、:：　")
    if not role or name in _ALL or not question or re.search(r"[@＠]|![a-zA-Z]", question):
        return None
    return role, question


def command(
    text: str,
    bot_name: str,
    aliases: dict[str, str] | None = None,
    *,
    single_target: bool = False,
) -> tuple[str, str] | None:
    text = text.strip()
    if text.startswith("!") and text[1:].lower() in _CONTROLS:
        return text[1:].lower(), ""
    roles = set()
    direct = re.match(r"^!(team|dev|research|qa)(?:\s+|$)", text, re.IGNORECASE)
    japanese = re.match(r"^(?:(?:みんな|全員)(?:へ)?[、,：:\s]+|指示[:：]\s*)", text)
    if direct or japanese:
        roles.add(direct[1].lower() if direct else "team")
        text = text[(direct or japanese).end() :].strip()
    else:
        for _ in range(6):
            token = _MENTION.match(text)
            if not token:
                break
            name = reading(token[1].lower().replace("．", "."))
            name = (aliases or {}).get(name, name)
            if name in _ALL or name == bot_name.lower():
                roles.add("team")
            elif name in _DIRECT:
                roles.add(name)
            else:
                return None
            text = text[token.end() :].lstrip(" \n\t\r,、:：　")
    if not roles or text.startswith(("@", "＠")):
        return None
    if not text or text == "!help":
        return "help", ""
    if text.startswith("!"):
        return (text[1:], "") if text[1:] in _CONTROLS else None
    # A DM has one addressee. Only a registered room may combine
    # several distinct mentions into a single team assignment.
    if len(roles) > 1 and (single_target or not roles & {"team", "dev"}):
        return "help", ""
    role = "team" if roles & {"team", "dev"} else next(iter(roles))
    return role, text


def _require(condition):
    if not condition:
        raise ValueError("オフィスの部屋ID、種別、本人とBotを含む全メンバーを確認してください。")


class Office:
    def __init__(self, rooms, ledger, site, owner, speaker_ids=None):
        self.rooms, self.ledger = rooms, ledger
        self.site, self.owner = site, owner
        self.speaker_ids = dict(speaker_ids or {})
        self._pause_keys = {
            channel: hashlib.sha256(
                json.dumps([site, owner, channel, kind, sorted(users)]).encode()
            ).digest()
            for channel, (kind, users) in rooms.items()
        }
        # Changing the authors must never reactivate a paused room or reuse a DM topic.
        self._keys = self._pause_keys
        if self.speaker_ids:
            roles = json.dumps(self.speaker_ids, sort_keys=True).encode()
            self._keys = {
                room: hashlib.sha256(key + roles).digest() for room, key in self._pause_keys.items()
            }
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS office_threads (
                    room_key BLOB NOT NULL, root TEXT NOT NULL,
                    dm TEXT NOT NULL, topic TEXT NOT NULL,
                    PRIMARY KEY(room_key,root), UNIQUE(dm,topic)
                );
                CREATE TABLE IF NOT EXISTS office_paused (room_key BLOB PRIMARY KEY);
            """)

    @classmethod
    def load(cls, path: Path, ledger: Ledger, site: str, owner: str) -> Office:
        raw = json.loads(path.read_bytes(), object_pairs_hook=_unique)
        _require(isinstance(raw, dict) and set(raw) in ({"rooms"}, {"rooms", "speakers"}))
        _require(isinstance(raw["rooms"], list) and 1 <= len(raw["rooms"]) <= 20)
        rooms = {}
        for row in raw["rooms"]:
            _require(isinstance(row, dict) and set(row) == {"channel_id", "type", "members"})
            channel, kind, users = row["channel_id"], row["type"], row["members"]
            _require(isinstance(channel, str) and _ID.fullmatch(channel) and channel not in rooms)
            _require(
                kind in ("G", "P")
                and isinstance(users, list)
                and (3 if kind == "G" else 2) <= len(users) <= 64
            )
            _require(all(isinstance(uid, str) and _ID.fullmatch(uid) for uid in users))
            _require(owner in users and len(set(users)) == len(users))
            rooms[channel] = (kind, frozenset(users))
        ids = raw.get("speakers")
        if "speakers" in raw:
            _require(isinstance(ids, dict) and set(ids) == {"Research", "Dev", "QA"})
            _require(all(isinstance(uid, str) and _ID.fullmatch(uid) for uid in ids.values()))
            actors = set(ids.values())
            _require(len(actors) == 3 and owner not in actors)
            _require(all(actors <= users and len(users) >= 5 for _, users in rooms.values()))
        return cls(rooms, ledger, site, owner, ids)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.ledger.path, timeout=2)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            yield db

    def key(self, scope):
        _require(
            scope.site == self.site
            and scope.owner == self.owner
            and scope.channel in self.rooms
            and _ID.fullmatch(scope.root)
        )
        return self._keys[scope.channel]

    def bind(self, scope: Scope, dm: str, topic: str):
        _require(_ID.fullmatch(dm) and _ID.fullmatch(topic) and dm not in self.rooms)
        with self.db() as db:
            try:
                db.execute(
                    "INSERT INTO office_threads VALUES (?,?,?,?)",
                    (self.key(scope), scope.root, dm, topic),
                )
            except sqlite3.IntegrityError:
                raise ValueError("既存の専用DMに別の案件を登録できません。") from None

    def private(self, scope):
        with self.db() as db:
            return db.execute(
                "SELECT dm,topic FROM office_threads WHERE room_key=? AND root=?",
                (self.key(scope), scope.root),
            ).fetchone()

    def source(self, dm, topic):
        with self.db() as db:
            row = db.execute(
                "SELECT room_key,root FROM office_threads WHERE dm=? AND topic=?", (dm, topic)
            ).fetchone()
        if row:
            for channel, key in self._keys.items():
                if key == row[0]:
                    return Scope(self.site, self.owner, channel, row[1])
        return None

    def restore(self, transport):
        with self.db() as db:
            for key in self._keys.values():
                for dm, topic in db.execute(
                    "SELECT dm,topic FROM office_threads WHERE room_key=?", (key,)
                ):
                    transport.trust_topic(dm, topic)

    def pause(self, channel, value):
        statement = (
            "INSERT OR IGNORE INTO office_paused VALUES (?)"
            if value
            else "DELETE FROM office_paused WHERE room_key=?"
        )
        with self.db() as db:
            db.execute(statement, (self._pause_keys[channel],))

    def paused(self, channel):
        with self.db() as db:
            return bool(
                db.execute(
                    "SELECT 1 FROM office_paused WHERE room_key=?", (self._pause_keys[channel],)
                ).fetchone()
            )
