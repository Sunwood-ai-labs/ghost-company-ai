"""Private waiting-list controls. Never quote the question back into a receipt."""

import re

from .briefs import Brief

ACTIONS = {"first", "edit", "remove", "send"}
REF = re.compile(r"Q-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}")
MISSING = Brief(
    "**順番待ちの相談が見つかりません**\nこの会話の `!ghost queue` で現在の番号を確認してください。",
    "**Request not found**\nUse `!ghost queue` to check the current references in this thread.",
    "warning",
)
NOT_READY = Brief(
    "**今は1件だけ送れません**\n回答中は完了を待ち、`!ghost pause` で保留してから番号を指定してください。",
    "**Cannot send one request yet**\nWait for the current reply and use `!ghost pause` before sending one item.",
    "warning",
)
INVALID = Brief(
    "**順番待ちの操作を確認してください**\n`!ghost queue` で番号を確認します。編集時は番号の後に4,000文字以内の質問を書きます。先頭にコマンドや指名は使えません。",
    "**Check this request**\nUse `!ghost queue` for the reference. To edit, add a question of up to 4,000 characters. Do not start with a command or a mention.",
    "warning",
)


def reference(run):
    key = run.job_id.upper()
    return f"Q-{key[:4]}-{key[4:8]}-{key[8:12]}"


def receipt(run, verb):
    label = {
        "queued": ("順番待ちに追加しました", "Added to the queue"),
        "remove": ("順番待ちから取り消しました", "Removed from the queue"),
        "edit": ("質問を差し替えました", "Question updated"),
        "first": ("次の順番に移しました", "Moved to the front"),
        "send": ("この1件だけ送ります", "Sending just this question"),
    }[verb]
    ref = reference(run)
    return Brief(
        f"**{label[0]}**\n`{ref}`　この会話の順番待ちは `!ghost queue` で確認できます。",
        f"**{label[1]}**\n`{ref}`  View requests in this thread with `!ghost queue`.",
        "saved",
    )


def listing(line):
    refs = [reference(run) for run, _ in line.waiting] if line else []
    active = int(bool(line and line.current))
    paused = line and line.paused
    ja = f"**{'保留中' if paused else '受付中'}**\n回答中 {active}件、順番待ち {len(refs)}件。"
    en = f"**{'Paused' if paused else 'Accepting requests'}**\nAnswering {active} · Waiting {len(refs)}"
    if refs:
        sequence = "\n\n" + "\n".join(f"- `{ref}`" for ref in refs) + "\n\n"
        ref = refs[0]
        ja += sequence + (
            f"先頭へ `!ghost first {ref}`\n質問の置換 `!ghost edit {ref} …`\n"
            f"取消 `!ghost remove {ref}`\n保留中に1件だけ送る `!ghost send {ref}`\n"
            "全件取消 `!ghost clear`\n"
        )
        en += sequence + (
            f"First `!ghost first {ref}`\nReplace question `!ghost edit {ref} …`\n"
            f"Remove `!ghost remove {ref}`\nSend one while paused `!ghost send {ref}`\n"
            "Clear waiting requests `!ghost clear`\n"
        )
    else:
        ja += "\n"
        en += "\n"
    return Brief(
        ja + ("再開 `!ghost resume`" if paused else "次から保留 `!ghost pause`"),
        en + ("Resume `!ghost resume`" if paused else "Pause after this reply `!ghost pause`"),
        "help",
    )
