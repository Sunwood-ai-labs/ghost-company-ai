"""Seed private, per-user Mattermost sidebar categories in the disposable company."""

from tools.acceptance import require

# Mattermost inserts a newly created custom category above earlier ones.
LABELS = {
    "ja": ("全社", "部署", "共同案件"),
    "en": ("Company-wide", "Departments", "Projects"),
}


async def organize(mm, team, common, rooms, members, directory):
    """Run once before the five synthetic participants sign in to the browser."""
    for handle, (uid, token) in {"ceo": (mm.owner, mm.admin), **members}.items():
        profile = await mm.api("/users/me", token=token)
        require(profile["id"] == uid and profile["username"] == handle)
        locale = "en" if handle in {"haru", "kanade"} else "ja"
        categories = [
            common,
            [
                rooms[k]["id"]
                for k, row in directory.items()
                if k != "hinata" and (handle == "ceo" or handle in row[3])
            ],
            [rooms["hinata"]["id"]],
        ]
        await _seed(mm, team, uid, token, dict(zip(LABELS[locale], categories, strict=True)))


async def _seed(mm, team, uid, token, layout):
    path = f"/users/{uid}/teams/{team}/channels/categories"
    before = await mm.api(path, token=token)
    rows = before["categories"]
    original = {r["id"]: r for r in rows}
    require({r["type"] for r in rows} == {"favorites", "channels", "direct_messages"})
    require(len(original) == len(rows) == len(before["order"]) == 3)
    require(set(before["order"]) == set(original))
    require(all(r["team_id"] == team and r["user_id"] == uid for r in rows))
    visible = next(r for r in rows if r["type"] == "channels")
    targets = [cid for ids in layout.values() for cid in ids]
    # Never move a favorite or a channel not already in this person's default list.
    require(len(targets) == len(set(targets)) and all(layout.values()))
    require(set(targets) == set(visible["channel_ids"]))
    new = []
    for name, ids in reversed(layout.items()):
        category = await mm.api(
            path,
            {
                "team_id": team,
                "user_id": uid,
                "display_name": name,
                "sorting": "manual",
                "channel_ids": ids,
            },
            token=token,
        )
        require(category["type"] == "custom" and category["display_name"] == name)
        require(category["channel_ids"] == ids and category["sorting"] == "manual")
        new.insert(0, category["id"])
    after = await mm.api(path, token=token)
    groups = {r["id"]: r for r in after["categories"]}
    require([key for key in after["order"] if key in original] == before["order"])
    require([key for key in after["order"] if key not in original] == new)
    require(len(groups) == len(original) + len(new))
    for key, row in original.items():
        expected = [] if row["type"] == "channels" else row["channel_ids"]
        actual = groups[key]["channel_ids"] or []
        require(groups[key]["sorting"] == row["sorting"])
        # Recent-DM order is dynamic, including ties while bootstrapping a new team.
        if row["type"] == "direct_messages" and row["sorting"] == "recent":
            require(sorted(actual) == sorted(expected or []))
        else:
            require(actual == (expected or []))
    for key, (name, ids) in zip(new, layout.items(), strict=True):
        group = groups[key]
        require(group["team_id"] == team and group["user_id"] == uid)
        require(group["display_name"] == name and group["channel_ids"] == ids)
        require(group["type"] == "custom" and not group["collapsed"])
