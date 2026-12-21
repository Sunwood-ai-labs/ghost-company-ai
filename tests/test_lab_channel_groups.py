import asyncio
from copy import deepcopy

import pytest

from tools.lab_channel_groups import organize
from tools.lab_company import DIRECTORY, STAFF

COMMON = ["directory", "news", "chat"]
ROOMS = {key: {"id": f"room-{key}"} for key in DIRECTORY}
MEMBERS = {name: (f"user-{name}", f"session-{name}") for name in STAFF}
JA = ("全社", "部署", "共同案件")
EN = ("Company-wide", "Departments", "Projects")
EXPECTED = {
    "ceo": (JA, ["sales", "dev", "qa", "ops"]),
    "haru": (EN, ["sales"]),
    "haruka": (JA, ["dev"]),
    "aoi": (JA, ["qa"]),
    "kanade": (EN, ["dev", "ops"]),
}


def sidebar(name, departments):
    def row(kind, channels, sorting="manual"):
        return {
            "id": kind,
            "type": kind,
            "user_id": f"user-{name}",
            "team_id": "team",
            "channel_ids": channels,
            "sorting": sorting,
        }

    visible = COMMON + [f"room-{key}" for key in departments] + ["room-hinata"]
    return [
        row("favorites", ["starred"]),
        row("channels", visible),
        row("direct_messages", ["first", "second"], "recent"),
    ]


class FakeMattermost:
    owner, admin = "user-ceo", "session-ceo"

    def __init__(self, readback=None):
        self.rows = {name: sidebar(name, deps) for name, (_, deps) in EXPECTED.items()}
        self.readback = readback
        self.writes = []

    async def api(self, path, data=None, *, token):
        name = token.removeprefix("session-")
        uid = f"user-{name}"
        assert token == f"session-{name}"
        if path == "/users/me":
            return {"username": name, "id": uid}
        assert path == f"/users/{uid}/teams/team/channels/categories"
        rows = self.rows[name]
        if data is None:
            snapshot = deepcopy(rows)
            if len(rows) == 6 and self.readback:
                self.readback(snapshot)
            return {"categories": snapshot, "order": [r["id"] for r in snapshot]}

        self.writes.append(name)
        assert data["user_id"] == uid and data["team_id"] == "team"
        assert data["sorting"] == "manual"
        for cid in data["channel_ids"]:
            assert cid in rows[1]["channel_ids"]
            rows[1]["channel_ids"].remove(cid)
        created = dict(deepcopy(data), id=str(len(rows)), type="custom", collapsed=False)
        rows.insert(2, created)
        return deepcopy(created)

    def run(self):
        asyncio.run(organize(self, "team", COMMON.copy(), ROOMS, MEMBERS, DIRECTORY))


def test_native_categories_for_each_participant_allow_recent_dm_reordering():
    mm = FakeMattermost(lambda rows: rows[-1]["channel_ids"].reverse())
    mm.run()
    for name, (labels, departments) in EXPECTED.items():
        favorites, channels, *groups, dms = mm.rows[name]
        assert favorites["channel_ids"] == ["starred"]
        assert channels["channel_ids"] == []
        assert dms["channel_ids"] == ["first", "second"]
        assert tuple(group["display_name"] for group in groups) == labels
        assert [group["channel_ids"] for group in groups] == [
            COMMON,
            [f"room-{key}" for key in departments],
            ["room-hinata"],
        ]


@pytest.mark.parametrize("state", ["custom", "favorite", "missing", "extra"])
def test_refuses_to_rearrange_an_unexpected_sidebar(state):
    mm = FakeMattermost()
    rows = mm.rows["ceo"]
    if state == "custom":
        rows.append(dict(rows[0], id="mine", type="custom", channel_ids=[]))
    elif state == "favorite":
        rows[0]["channel_ids"].append(rows[1]["channel_ids"].pop())
    elif state == "missing":
        rows[1]["channel_ids"].remove("room-sales")
    else:
        rows[1]["channel_ids"].append("unrelated")
    before = deepcopy(mm.rows)
    with pytest.raises(ValueError, match="照合失敗"):
        mm.run()
    assert not mm.writes
    assert mm.rows == before


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda rows: rows[2].update(user_id="another"),
        lambda rows: rows[2].update(team_id="another"),
        lambda rows: rows[2].update(collapsed=True),
        lambda rows: rows[3].update(channel_ids=["foreign"]),
        lambda rows: rows[3].update(display_name="wrong"),
        lambda rows: rows[0].update(channel_ids=[]),
        lambda rows: rows[-1].update(channel_ids=["second", "other"]),
        lambda rows: rows[-1].update(channel_ids=["first", "first", "second"]),
        lambda rows: rows.reverse(),
    ],
)
def test_detects_corrupt_readback_after_successful_creates(corrupt):
    mm = FakeMattermost(corrupt)
    with pytest.raises(ValueError, match="照合失敗"):
        mm.run()
    assert mm.writes == ["ceo"] * 3


def test_manual_dm_order_must_stay_intact():
    mm = FakeMattermost(lambda rows: rows[-1]["channel_ids"].reverse())
    mm.rows["ceo"][-1]["sorting"] = "manual"
    with pytest.raises(ValueError, match="照合失敗"):
        mm.run()
    assert mm.writes == ["ceo"] * 3
