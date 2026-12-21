"""Short, explicit owner notes. Shared validation for the receiver and isolated SDK."""

from __future__ import annotations

import re
import unicodedata

COMMANDS = {"remember", "forget", "recall", "notes"}
GUIDE = (
    "**この会話のメモ**\n"
    "保存　`!ghost remember 会場 星見ホール`\n"
    "一覧　`!ghost notes`　確認　`!ghost recall 会場`\n"
    "削除　`!ghost forget 会場`\n"
    "名前は24文字、本文は1行240文字まで。リンク・メンション・コマンドは含められません。"
    "メモはこの会話専用です。保存・確認・削除ではモデルを呼び出しません。\n"
    "相談　`!ghost use 会場 どこで集合？` と送ると、指定メモと質問が担当のモデルに渡ります。"
)
_KEY = re.compile(r"[\w-]{1,24}")
_PREFIX = "ghostco-note-"
LIMIT = 12


def parse(text):
    if not isinstance(text, str) or not text.replace("　", " ").isprintable() or len(text) > 300:
        raise ValueError("invalid note")
    fields = text.split(maxsplit=3)
    if len(fields) < 2 or fields[0] != "!ghost" or fields[1] not in COMMANDS:
        raise ValueError("invalid command")
    verb = fields[1]
    if verb == "notes" and len(fields) == 2:
        return verb, "", ""
    if (
        verb == "notes"
        or len(fields) != (4 if verb == "remember" else 3)
        or not _KEY.fullmatch(fields[2])
    ):
        raise ValueError("invalid note key")
    value = fields[3].strip() if verb == "remember" else ""
    # The stored value can be echoed in Mattermost only as a short, inert text fragment.
    if verb == "remember" and (
        not 0 < len(value) <= 240
        or any(c in value for c in "<>@＠!`\\")
        or re.search(r"https?:|www\.|\]\(", value, re.IGNORECASE)
        or unicodedata.normalize("NFC", value) != value
    ):
        raise ValueError("invalid note value")
    return verb, fields[2], value


def manage(session, text):
    verb, key, value = parse(text)
    name = _PREFIX + key
    owner = session.identity
    keys = sorted(
        token[len(_PREFIX) :]
        for token, record in owner.memory()["entries"].items()
        if token.startswith(_PREFIX)
        and _KEY.fullmatch(token[len(_PREFIX) :])
        and record.get("visibility") == "private"
    )
    if verb == "notes":
        if len(keys) > LIMIT:
            raise ValueError("too many notes")
        return keys
    old = owner.memory_entry(name, scope="private")
    if old and (old.get("visibility") != "private" or key not in keys):
        raise ValueError("not a private note")
    if verb == "remember":
        if old:
            return "exists"
        if len(keys) >= LIMIT:
            return "full"
        session.remember(name, value, scope="private", visibility="private")
        saved = owner.memory_entry(name, scope="private")
        if not saved or saved["text"] != value or saved.get("visibility") != "private":
            raise ValueError("note mismatch")
        return "saved"
    if not old:
        return "missing"
    if verb == "recall":
        value = old["text"]
        if not isinstance(value, str) or parse(f"!ghost remember {key} {value}") != (
            "remember",
            key,
            value,
        ):
            raise ValueError("unreadable note")
        return {"value": value}
    if not session.forget(name, scope="private")["deleted"] or owner.memory_entry(
        name, scope="private"
    ):
        raise ValueError("could not forget")
    return "removed"


def checked_value(key, result):
    if isinstance(result, dict) and set(result) == {"value"}:
        value = result["value"]
        if isinstance(value, str) and parse(f"!ghost remember {key} {value}") == (
            "remember",
            key,
            value,
        ):
            return value
    raise ValueError("unexpected note response")


def receipt(text, result):
    from .briefs import Brief

    verb, key, _ = parse(text)
    if (
        verb == "notes"
        and isinstance(result, list)
        and len(result) <= LIMIT
        and all(isinstance(k, str) and _KEY.fullmatch(k) for k in result)
    ):
        if not result:
            return Brief(
                "**この会話にメモはありません**\n`!ghost remember 会場 星見ホール` のように、名前と内容を指定して保存できます。",
                "**No notes in this thread**\nTo save one, send `!ghost remember 会場 星見ホール`.",
                "help",
            )
        names = ", ".join(f"`{k}`" for k in result)
        return Brief(
            f"**この会話のメモ**\n{names}\n\n`!ghost recall {result[0]}` で最初のメモを確認できます。\n`!ghost use {result[0]} 質問` でこのメモもモデルに送ります。",
            f"**Notes in this thread**\n{names}\n\nRead the first note with `!ghost recall {result[0]}`.\nUse `!ghost use {result[0]} question` to send it to the model.",
            "help",
        )
    if verb in ("recall", "forget") and result == "missing":
        return Brief(
            f"**メモが見つかりません**\nこの会話に `{key}` はありません。`!ghost notes` で一覧を確認できます。",
            f"**Note not found**\nThere is no `{key}` in this thread. Check `!ghost notes`.",
            "warning",
        )
    if verb == "remember":
        if result == "exists":
            return Brief(
                f"**登録済みのメモです**\n`!ghost recall {key}` で内容を確認できます。変更する場合は `!ghost forget {key}` で削除してから保存してください。",
                f"**This note already exists**\nReview it with `!ghost recall {key}`. To replace it, send `!ghost forget {key}` first.",
                "warning",
            )
        if result == "full":
            return Brief(
                f"**メモは{LIMIT}件までです**\n`!ghost notes` で一覧を確認できます。",
                f"**This thread has {LIMIT} notes**\nCheck `!ghost notes` before adding another.",
                "warning",
            )
        if result == "saved":
            return Brief(
                f"**この会話にメモを保存しました**\n`!ghost recall {key}` で確認できます。モデルには送っていません。",
                f"**Note saved in this thread**\nRead it with `!ghost recall {key}`. It was not sent to the model.",
                "saved",
            )
    if verb == "recall":
        value = checked_value(key, result)
        return Brief(
            f"**この会話のメモ**\n`{key}`　`{value}`",
            f"**Thread note**\n`{key}`  `{value}`",
            "help",
        )
    if verb == "forget" and result == "removed":
        return Brief(
            f"**メモを削除しました**\n`{key}` を削除しました。すでに送信した投稿は残ります。",
            f"**Note deleted**\n`{key}` was removed. Existing messages remain in this thread.",
            "saved",
        )
    raise ValueError("unexpected note response")


def help_reply():
    from .briefs import Brief

    return Brief(
        GUIDE,
        "**Thread notes**\nSave  `!ghost remember 会場 星見ホール`\nList  `!ghost notes`  Read  `!ghost recall 会場`\nDelete  `!ghost forget 会場`\nUse a name of up to 24 characters and one line of up to 240 characters. Leave out links, mentions and commands. Saving, reading and deleting notes here make no model calls.\nSend `!ghost use 会場 Where do we meet?` to share that note and the question with this thread's model.",
        "help",
    )
