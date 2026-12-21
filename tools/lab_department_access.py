"""Check department membership against an installed plugin in a disposable Lab."""

import asyncio

import httpx

from ghostco.drive import Drive, DriveError
from ghostco.plugin import ID
from tools.lab_mattermost import check

_GROUPS = {"haru": {"sales"}, "haruka": {"dev"}, "aoi": {"qa"}, "kanade": {"ops", "dev"}}


async def _request(mm, team, token, channel=None, registered=None):
    payload = None
    if channel is not None:
        check(bool(channel) and type(registered) is bool, "invalid department update")
        payload = {"channel_id": channel, "registered": registered}
    else:
        check(registered is None, "missing department channel")
    try:
        return await mm.client.request(
            "GET" if payload is None else "POST",
            f"/plugins/{ID}/departments/{team}",
            headers={
                "Authorization": "Bearer " + token,
                "X-Requested-With": "XMLHttpRequest",
                "X-Ghost-Departments": "1",
            },
            json=payload,
            follow_redirects=False,
            auth=None,
        )
    except httpx.HTTPError:
        raise AssertionError("department request failed") from None


async def registry(
    mm, team: str, token: str, channel: str | None = None, registered: bool | None = None
) -> dict:
    response = await _request(mm, team, token, channel, registered)
    check(response.status_code == 200, f"department request failed ({response.status_code})")
    try:
        data = response.json()
    except ValueError:
        raise AssertionError("invalid department JSON") from None
    check(
        isinstance(data, dict)
        and data.get("team_id") == team
        and type(data.get("can_manage")) is bool
        and isinstance(data.get("channels"), list),
        "invalid department response",
    )
    seen = {}
    for row in data["channels"]:
        check(
            isinstance(row, dict)
            and all(isinstance(row.get(k), str) and row[k] for k in ("id", "name", "display_name"))
            and type(row.get("registered")) is bool
            and row["id"] not in seen,
            "invalid department entry",
        )
        seen[row["id"]] = row["registered"]
    if channel is not None:
        check(data["can_manage"] and seen.get(channel) is registered, "update not reflected")
    return data


async def _denied(call):
    try:
        await call
    except DriveError as exc:
        check("HTTP 403" in str(exc), "unexpected Drive error")
    else:
        raise AssertionError("unexpected Drive access")


async def exercise(mm, team, rooms, members):
    """Require seeded private rooms and reserve time to restore the dual membership."""
    async with asyncio.timeout(60):
        departments = {"sales", "dev", "qa", "ops"}
        check(
            set(rooms) == departments | {"hinata"} and set(members) == set(_GROUPS), "bad fixture"
        )
        check(len({r["id"] for r in rooms.values()}) == 5, "duplicate rooms")
        check(len({r["text"] for r in rooms.values()}) == 5, "indistinguishable briefs")
        check(len({mm.owner, *(uid for uid, _ in members.values())}) == 5, "duplicate users")
        revisions = {}

        async def verify(uid, token, groups, *, manager=False):
            data = await registry(mm, team, token)
            check(data["can_manage"] is manager, "incorrect department management permission")
            rows = {row["id"]: row for row in data["channels"]}
            expected = {rooms[key]["id"] for key in groups}
            if manager:
                check(rooms["hinata"]["id"] in rows, "missing shared room")
                visible = {key for key, row in rows.items() if row["registered"]}
            else:
                visible = set(rows)
            check(visible == expected, "incorrect department visibility")
            drive = Drive(mm.client, mm.site, token, uid)
            for key, room in rooms.items():
                channel = room["id"]
                if key not in groups and key != "hinata":
                    await _denied(drive.list(channel))
                    await _denied(drive.read(revisions[key]))
                    continue
                if manager or key in groups:
                    row = rows[channel]
                    check(
                        row["name"] == room["name"]
                        and row["display_name"] == room["display_name"]
                        and row["registered"] is (key in groups),
                        "incorrect department details",
                    )
                items = await drive.list(channel)
                brief = max(
                    (r for r in items if r.case == "HINATA" and r.name == "Brief.md"),
                    key=lambda r: r.version,
                    default=None,
                )
                check(brief is not None, "missing brief")
                if manager:
                    revisions[key] = brief
                check(brief == revisions[key], "incorrect brief revision")
                check(await drive.read(brief) == room["text"].encode(), "incorrect brief content")

        uid, token = members["kanade"]
        channel = rooms["dev"]["id"]
        path = f"/channels/{channel}/members"
        restore = False
        try:
            async with asyncio.timeout(45):
                await verify(mm.owner, mm.admin, departments, manager=True)
                for person, groups in _GROUPS.items():
                    user, credential = members[person]
                    await verify(user, credential, groups)
                    denied = await _request(mm, team, credential, rooms["hinata"]["id"], True)
                    check(denied.status_code == 403, "employee registration not rejected")
                await verify(mm.owner, mm.admin, departments, manager=True)
                identity = await mm.api("/users/me", token=token)
                check(identity["id"] == uid, "dual member identity mismatch")
                restore = True
                await mm.api(f"{path}/{uid}", method="DELETE")
                await verify(uid, token, {"ops"})
        finally:
            if restore:
                result = await mm.api(path, {"user_id": uid})
                check(
                    result.get("user_id") == uid and result.get("channel_id") == channel,
                    "membership restoration failed",
                )
        await verify(uid, token, _GROUPS["kanade"])
