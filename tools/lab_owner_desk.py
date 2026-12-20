"""Owner-only checks inside the running disposable speakers lab."""

import asyncio
import re
import sqlite3
import unicodedata
from contextlib import ExitStack, closing
from unittest.mock import patch

from ghostco.host import Host
from ghostco.model import Model
from tools.acceptance import require
from tools.drive_evidence import record
from tools.lab_office import until

QUESTION = "!ask @タクミ 何を頼める？"
GUIDE = (
    "**タクミ（開発）**　調査とQAの担当と一緒に修正します。依頼例「保存時のエラーを直して」\n"
    "詳しい依頼や承認はリン（受付）のDMへどうぞ。"
)


def _ledger(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return (
            db.execute("SELECT * FROM jobs ORDER BY job_id").fetchall(),
            db.execute("SELECT * FROM approvals ORDER BY rowid").fetchall(),
            db.execute("SELECT * FROM model_calls ORDER BY rowid").fetchall(),
        )


async def _people(dm, dev):
    identity = f"dev / Bot {dev} / 人格 labdev"
    await dm("!identity bind dev labdev", identity, "登録しました")
    await dm("!identity show dev", identity)
    added = await dm("!memory add dev memo42 結論を先に書く", "未許可")
    token = re.search(r"!memory show dev ([a-f0-9]{32})\b", added)[1]
    await dm(f"!memory allow dev {token}", "先に !memory show")
    await dm(
        f"!memory show dev {token}", "dev / labdev / seen", "出典:memo42", "本文:結論を先に書く"
    )
    await dm(f"!memory allow dev {token}", "再利用を許可しました")
    await dm("!memory list dev", token + " allowed")
    await dm(f"!memory revoke dev {token}", "許可を取り消しました")
    await dm("!memory list dev", token + " pending")
    await dm("!identity unbind dev", "紐付けと記憶を削除")
    await dm("!identity show dev", "未登録です")


async def _skill(dm):
    await dm("!skill trust labsource", "出典 labsource を信頼しました")
    await dm("!skill add Dev labdraft labsource 修正箇所を列記", "Dev labdraft v1 未承認")
    await dm("!skill show QA labdraft", "該当する登録はありません")
    shown = await dm("!skill show Dev labdraft", "修正箇所を列記", "labsource(信頼済み)")
    digest = re.search(r"SHA-256 ([a-f0-9]{64})\b", shown)[1]
    approve = "!skill approve Dev labdraft 1 "
    require(approve + digest in shown)
    wrong = ("1" if digest[0] == "0" else "0") + digest[1:]
    await dm(approve + wrong, "版またはハッシュが異なります")
    require("修正箇所を列記" not in await dm("!skill draft Dev labdraft", "未承認"))
    await dm(approve + digest, "Dev labdraft v1 承認済み")
    await dm("!skill draft Dev labdraft", "下書き(未送信)", "修正箇所を列記")
    await dm("!skill revoke labsource", "承認を撤回しました")
    require("修正箇所を列記" not in await dm("!skill draft Dev labdraft", "未承認", "未信頼"))


async def _rules(dm):
    at = "2027-01-05T09:00"
    rule = "検査予定"
    await dm(f"!rule create {rule} at={at} budget=500", f"{rule} v1 create 有効", at)
    preview = f"!rule preview {rule} now={at}"
    await dm(preview, "判定のみ・実行なし・送信なし", "指定時刻・未承認のため停止")
    await dm(f"!rule cancel {rule}", "v2 cancel 取消済み")
    await dm(preview, "取消済み")
    await dm(f"!rule history {rule}", "v2 cancel 取消済み", "v1 create 有効")


async def exercise(mm, channel, speakers, *, settings, browser):
    """Run after the previous lab jobs settle and before cancelling cli.serve."""
    require(re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}", mm.site))
    require(str(mm.client.base_url).rstrip("/") == mm.site)
    require((await mm.api("/users/me"))["id"] == mm.owner)
    require((await mm.api(f"/channels/{channel}"))["type"] == "P")
    require((await mm.api(f"/channels/{mm.dm}"))["type"] == "D")
    ledger = _ledger(settings.ledger)
    room_before = {p["id"] for p in await mm.posts(channel)}
    private = {p["id"] for p in await mm.posts()}
    foreign = {p["id"] for p in await mm.posts(mm.foreign)}

    async def dm(command, *expected):
        request = await mm.post(command)
        require(request["user_id"] == mm.owner and not request["root_id"])
        root = request["id"]

        async def read():
            return [p for p in await mm.posts() if p["root_id"] == root]

        (reply,) = await until(read, 10)
        require(reply["channel_id"] == mm.dm and reply["user_id"] == mm.bot)
        require(not reply["edit_at"] and not reply["delete_at"])
        private.update((root, reply["id"]))
        text = unicodedata.normalize("NFKC", await record(mm, reply))
        require(all(fragment in text for fragment in expected))
        require("!approve " not in text and "承認待ち" not in text)
        return text

    with ExitStack() as guards:
        calls = [
            guards.enter_context(patch.object(target, method, side_effect=AssertionError(method)))
            for target, method in (
                (Model, "propose"),
                (Model, "read"),
                (Host, "prepare"),
                (Host, "execute"),
                (Host, "lookup"),
                (Host, "refresh"),
                (Host, "stop"),
                (browser, "select"),
                (browser, "ask"),
            )
        ]
        calls.append(
            guards.enter_context(
                patch.object(browser, "check", create=True, side_effect=AssertionError)
            )
        )
        async with asyncio.timeout(60):
            guest = await mm.post(QUESTION, channel=channel, token=mm.other)
            outsider = await mm.post("!tools", channel=mm.foreign, token=mm.other)
            require(guest["user_id"] == outsider["user_id"] == mm.third)
            owner = await mm.post(QUESTION, channel=channel)
            require(owner["user_id"] == mm.owner and not owner["root_id"])

            async def answer():
                return [p for p in await mm.posts(channel) if p["root_id"] == owner["id"]]

            (guide,) = await until(answer, 10)
            require(guide["user_id"] == speakers["Dev"] and guide["message"] == GUIDE)
            require(guide["props"].get("ghostco_role") == "Dev")
            require(not guide.get("file_ids") and not guide["props"].get("attachments"))
            require(not guide["edit_at"] and not guide["delete_at"])

            await dm("!tools", "連携設定(疎通未確認)", "speakers(設定済み)", "office(設定済み)")
            await dm("!tools speakers", "社員 Bot", "取消担当と方法:", "管理者が各トークンを失効")
            await _people(dm, speakers["Dev"])
            await _skill(dm)
            await _rules(dm)

            # The final DM round trip follows both guest events on the same socket.
            room = {p["id"]: p for p in await mm.posts(channel) if p["id"] not in room_before}
            require(set(room) == {owner["id"], guest["id"], guide["id"]})
            for post in (owner, guest):
                actual = room[post["id"]]
                require(actual["user_id"] == post["user_id"] and actual["message"] == QUESTION)
                require(not actual["root_id"] and not actual["edit_at"])
            require(room[guide["id"]]["message"] == GUIDE and not room[guide["id"]]["edit_at"])
            require(all(p["id"] in private for p in await mm.posts()))
            require({p["id"] for p in await mm.posts(mm.foreign)} - foreign == {outsider["id"]})
            require(_ledger(settings.ledger) == ledger)
            for call in calls:
                call.assert_not_called()
    print(
        "PASS owner desk Dev guide once, guest ignored, private commands, no jobs or votes",
        flush=True,
    )
