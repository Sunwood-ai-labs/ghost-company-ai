"""Exercise the installed Ghost Drive plugin, never a pre-existing Mattermost site."""

import asyncio
import json
import os
import sys
import traceback
from dataclasses import replace
from pathlib import Path

from ghostco.drive import Drive, DriveError
from ghostco.plugin import ID
from tools.acceptance import require
from tools.lab_mattermost import lab
from tools.lab_speakers import provision


async def refused(call, status):
    try:
        await call
    except DriveError as error:
        require(f"HTTP {status}" in str(error))
    else:
        raise AssertionError("unexpected drive access")


async def exercise(mm):
    team = (await mm.api(f"/channels/{mm.public}"))["team_id"]
    room = await mm.api(
        "/channels",
        {"team_id": team, "name": "handover", "display_name": "Customer success", "type": "P"},
    )
    channel = room["id"]
    ceo = Drive(mm.client, mm.site, mm.admin, mm.owner)
    support = Drive(mm.client, mm.site, mm.other, mm.third)
    bot = Drive(mm.client, mm.site, mm.token, mm.bot)
    require(await ceo.list(channel) == [])
    source = "移行日を決める前に、まず関係者の予定を確認してください。".encode()
    a = await ceo.put(channel, "青葉商店", "運用メモ.md", 0, source)
    await refused(support.list(channel), 403)
    await refused(support.read(a), 403)
    await refused(ceo.list(mm.public), 403)
    print("PASS private room outsiders and public scope denied", flush=True)
    for uid in (mm.bot, mm.third):
        await mm.api(f"/channels/{channel}/members", {"user_id": uid})
    require(await support.list(channel) == [a] and await support.read(a) == source)
    b = await support.put(
        channel, a.case, a.name, a.version, "移行日は金曜日。事前連絡は木曜まで。".encode()
    )
    require(b.version == 2 and b.author == mm.third)
    await refused(ceo.put(channel, a.case, a.name, 1, b"stale"), 409)
    require(await bot.list(channel) == [b, a])
    c = await bot.put(channel, a.case, "検査.csv", 0, b"check,pass\n" + bytes(range(256)) * 2100)
    require(c.size > 512 * 1024)
    secret = await bot.put(mm.dm, "owner", "approved.py", 0, b"print('example')\n")
    require(await ceo.read(secret) == b"print('example')\n")
    await refused(support.read(secret), 403)
    await refused(support.read(replace(secret, channel=channel)), 404)
    print(
        "PASS second author, two revisions, stale write, multi-chunk file and private bot output",
        flush=True,
    )
    from tools.lab_drive_ui import exercise as exercise_ui

    output = Path(os.environ["GHOSTCO_SCREEN_DIR"])
    output.mkdir(parents=True, exist_ok=True)
    (output / "office-layout.json").write_text('{"passed":false}', encoding="utf8")
    await exercise_ui(mm, mm.site + "/labteam/channels/handover", channel, output)
    saved = await ceo.list(channel)
    require(len(saved) == 5 and saved[2:] == [c, b, a])
    require([item.version for item in saved[:2]] == [2, 1])
    require(
        await support.read(saved[0])
        == "展示会の設営メモ\n金曜の朝9時に正面入口で集合します。".encode()
    )
    await mm.api(f"/plugins/{ID}/disable", method="POST")
    await mm.api(f"/plugins/{ID}/enable", method="POST")
    require(await support.list(channel) == saved)
    require(any(row["id"] == ID for row in await mm.api("/plugins/webapp")))
    require(await ceo.read(a) == source)
    require(await support.read(b) == "移行日は金曜日。事前連絡は木曜まで。".encode())
    require(await bot.read(c) == b"check,pass\n" + bytes(range(256)) * 2100)
    print("PASS service restart retained exact revision bytes and author history", flush=True)
    (output / "office-layout.json").write_text(
        json.dumps(
            {"browser": "Chrome", "desktop": [1440, 900], "mobile": [390, 844], "versions": 2}
        ),
        encoding="utf8",
    )
    await mm.api(f"/channels/{channel}/members/{mm.third}", method="DELETE")
    await refused(support.list(channel), 403)
    await refused(support.read(b), 403)
    await refused(support.put(channel, a.case, a.name, 2, b"after"), 403)
    require(await ceo.list(channel) == saved)
    require(all(p["type"] and not p.get("file_ids") for p in await mm.posts(channel)))
    print(
        "PASS removal denies listing, exact revision and writes, with zero conversation files",
        flush=True,
    )


async def run():
    require(sys.platform == "linux" and Path(os.environ["GHOSTCO_LAB_DRIVE"]).is_file())
    async with asyncio.timeout(265), lab() as mm:
        await provision(mm)
        await exercise(mm)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception as exc:  # noqa: BLE001 - omit HTTP responses and session data
        where = [
            f"{Path(f.filename).name}@{f.lineno}"
            for f in traceback.extract_tb(exc.__traceback__)[-6:]
        ]
        detail = str(exc) if isinstance(exc, DriveError) else ""
        raise SystemExit(f"FAIL drive {type(exc).__name__} {where} {detail}") from None
