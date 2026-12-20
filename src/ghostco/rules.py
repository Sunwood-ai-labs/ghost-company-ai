"""Owner-DM rule snapshots and deterministic previews. No execution capability."""

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path

HELP = """本人DM専用。判定のみ。実行権限はなく、通知も送信しません。
!rule create 朝会 at=2027-01-05T09:00 notify=10 missed=skip retry=2 budget=500
!rule edit 朝会 notify=5
!rule preview 朝会 now=2027-01-05T09:00 spent=100 retries=0
!rule history 朝会 / !rule pause 朝会 / !rule resume 朝会 / !rule cancel 朝会
名前は英数字・日本語・_・- の1〜32文字。日時はJST、分単位。作成時はat必須。
notify=0〜1440分前（0は無効）、missed=skip または review、
retry=0〜10回、budget=0〜1000000円。既定は順に0、skip、0、0。
spentは使用済み0〜1000000円、retriesは次の再試行番号0〜10（0は初回）。省略時は0。
予定は日程と依頼下書きを管理。原典の行動木は行動を選択。
ここでは時刻や上限を照合し、候補には毎回新規承認が必要です。"""


@dataclass(frozen=True)
class Rule:
    at: str
    notify: int = 0
    missed: str = "skip"
    retry: int = 0
    budget: int = 0
    state: str = "有効"


def _time(value: str) -> datetime:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", value):
        raise ValueError
    return datetime.fromisoformat(value)


def evaluate(rule: Rule, now: str, *, spent: int = 0, retries: int = 0) -> str:
    """Compare a single JST minute. Even an eligible candidate has no authority."""
    remaining = (_time(rule.at) - _time(now)).total_seconds() // 60
    if rule.state != "有効":
        return rule.state
    if remaining > 0:
        return "通知候補" if remaining <= rule.notify else "時刻前"
    if remaining < 0 and rule.missed == "skip":
        return "過ぎた予定をスキップ"
    if spent >= rule.budget:
        return "予算上限に到達"
    if retries > rule.retry:
        return "リトライ上限超過"
    reason = "過ぎた予定を再確認" if remaining < 0 else "指定時刻"
    if retries:
        reason += f"・リトライ{retries}回目"
    return reason + "・未承認のため停止（新規承認が必要）"


_LIMITS = {"notify": 1440, "retry": 10, "budget": 1000000, "spent": 1000000, "retries": 10}


def _fields(args: list[str], preview: bool) -> dict:
    allowed = (
        {"now", "spent", "retries"} if preview else {"at", "notify", "missed", "retry", "budget"}
    )
    result = {}
    for arg in args:
        key, _, value = arg.partition("=")
        if key not in allowed or key in result:
            raise ValueError
        if key in _LIMITS:
            if not re.fullmatch("[0-9]{1,7}", value) or int(value) > _LIMITS[key]:
                raise ValueError
            result[key] = int(value)
        elif key == "missed":
            if value not in ("skip", "review"):
                raise ValueError
            result[key] = value
        else:
            _time(value)
            result[key] = value
    return result


def _summary(version: int, action: str, rule: Rule) -> str:
    return (
        f"v{version} {action} {rule.state} at={rule.at} JST notify={rule.notify} "
        f"missed={rule.missed} retry={rule.retry} budget={rule.budget}"
    )


def _command(db, scope, action, args):
    if action not in {"preview", "history"}:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS versions (
        site TEXT, owner TEXT, room TEXT, name TEXT, version INTEGER, action TEXT, data TEXT,
        PRIMARY KEY(site, owner, room, name, version))""")
    rows = db.execute(
        """SELECT version, action, data FROM versions
        WHERE site=? AND owner=? AND room=? AND name=? ORDER BY version DESC""",
        scope,
    )
    name = scope[-1]
    if action == "history":
        lines = [_summary(v, a, Rule(**json.loads(data))) for v, a, data in rows]
        return "\n".join([name, *lines]) if lines else "ルールが見つかりません。"
    row = rows.fetchone()
    if action == "create":
        if row:
            return "この名前は使用済みです。"
        fields = _fields(args, False)
        if "at" not in fields:
            raise ValueError
        rule = Rule(**fields)
        version = 1
    else:
        if not row:
            return "ルールが見つかりません。"
        version = row[0] + 1
        rule = Rule(**json.loads(row[2]))
        if action == "preview":
            fields = _fields(args, True)
            if "now" not in fields:
                raise ValueError
            return f"{name} {fields['now']} JST 判定のみ・実行なし・送信なし\n" + evaluate(
                rule, **fields
            )
        if rule.state == "取消済み":
            return "取消済みのため変更できません。"
        if action == "edit":
            rule = replace(rule, **_fields(args, False))
        else:
            state = {"pause": "一時停止", "resume": "有効", "cancel": "取消済み"}[action]
            if state == rule.state:
                return f"すでに{state}です。"
            rule = replace(rule, state=state)
    db.execute(
        "INSERT INTO versions VALUES (?,?,?,?,?,?,?)",
        (*scope, version, action, json.dumps(asdict(rule))),
    )
    return f"{name} {_summary(version, action, rule)}（判定専用）"


def handle(home: Path, site: str, owner: str, room: str, text: str) -> str:
    """Call only after transport verifies the owner and direct channel ID."""
    if not all(part.strip() for part in (site, owner, room)):
        return "本人DMを確認できません。"
    parts = text.split()
    if parts in (["!rule"], ["!rule", "help"]):
        return HELP
    if len(parts) < 3 or parts[0] != "!rule":
        return HELP
    _, action, name, *args = parts
    if not re.fullmatch(r"[a-zA-Z0-9ぁ-んァ-ヶ一-龯ー_-]{1,32}", name):
        return HELP
    if action in {"create", "edit", "preview"}:
        if not args:
            return HELP
    elif action not in {"history", "pause", "resume", "cancel"} or args:
        return HELP
    try:
        path = home / "rules.sqlite3"
        if action in {"preview", "history"}:
            if not path.exists():
                return "ルールが見つかりません。"
            connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
        else:
            connection = sqlite3.connect(path, timeout=2)
        with closing(connection) as db, db:
            return _command(db, (site, owner, room, name), action, args)
    except ValueError:
        return "入力を確認してください。\n" + HELP
    except (sqlite3.Error, TypeError):
        return "ルールを読み書きできません。"
