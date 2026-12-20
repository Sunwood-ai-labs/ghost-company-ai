import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from ghostco.ledger import Ledger, Scope
from ghostco.office import Office, command
from ghostco.speakers import Speakers

OWNER, COORD, ROOM, ROOT = (x * 26 for x in "ocmp")
IDS = {role: role[0].lower() * 26 for role in ("Research", "Dev", "QA")}
TOKENS = {role: f"fake-{role}" for role in IDS}
USERS = frozenset([OWNER, COORD, *IDS.values()])
ROOMS = {ROOM: ("P", USERS)}
SITE = "https://example.invalid"


@pytest.fixture
def api(monkeypatch):
    me = {role: {"id": uid, "username": "Bot-" + role, "is_bot": True} for role, uid in IDS.items()}
    owner = {"id": OWNER, "is_bot": False, "delete_at": 0}
    parent = {
        "id": ROOT,
        "channel_id": ROOM,
        "user_id": OWNER,
        "root_id": "",
        "message": "private",
        "props": {},
        "type": "",
        "edit_at": 0,
        "delete_at": 0,
    }
    members = [{"channel_id": ROOM, "user_id": uid} for uid in USERS]
    posts = []

    async def request(self, method, url, *, headers, json, **kwargs):
        role = headers["Authorization"].removeprefix("Bearer fake-")
        path = url.removeprefix(SITE + "/api/v4")
        if method == "POST":
            assert path == "/posts"
            posts.append((role, json))
            return httpx.Response(201, json=dict(json, id="s" * 26, user_id=IDS[role]))
        assert method == "GET"
        return httpx.Response(
            200,
            json={
                "/users/me": me[role],
                "/users/" + OWNER: owner,
                "/channels/" + ROOM: {"id": ROOM, "type": "P", "delete_at": 0},
                f"/channels/{ROOM}/members?per_page=200": members,
                "/posts/" + ROOT: parent,
            }[path],
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(client, "request", request)
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client(
            transport=httpx.MockTransport(lambda _: pytest.fail("unexpected HTTP request")),
            **kwargs,
        ),
    )
    return me, owner, parent, members, posts


def test_fixed_notices(api):
    async def run():
        speakers = Speakers(SITE, OWNER, ROOMS, IDS, TOKENS)
        try:
            with pytest.raises(RuntimeError):
                await speakers.announce(ROOM, ROOT, "QA")
            await speakers.start(COORD)
            assert speakers.aliases == {"bot-" + r.lower(): r.lower() for r in IDS}
            for role in IDS:
                await speakers.announce(ROOM, ROOT, role)
            with pytest.raises(ValueError):
                await speakers.announce(ROOM, ROOT, "private")
            assert api[-1] == [
                (
                    role,
                    {
                        "channel_id": ROOM,
                        "root_id": ROOT,
                        "message": text,
                        "props": {"ghostco_role": role},
                    },
                )
                for role, text in zip(
                    IDS,
                    [
                        "**シオリ（調査）**　登録資料を調べています。",
                        "**タクミ（開発）**　修正案を作っています。",
                        "**ミオ（QA）**　読み取り専用で検査します。",
                    ],
                    strict=True,
                )
            ]
        finally:
            await speakers.close()

    asyncio.run(run())


@pytest.mark.parametrize(
    "change",
    [
        {"username": "TEAM"},
        {"username": "Dev"},
        {"username": "bot-qa"},
        {"username": ""},
        {"username": "全員"},
        {"is_bot": False},
        {"id": IDS["QA"]},
    ],
)
def test_invalid_speaker(api, change):
    api[0]["Research"].update(change)
    check_rejected(api)


def check_rejected(api, coord=COORD):
    async def run():
        speakers = Speakers(SITE, OWNER, ROOMS, IDS, TOKENS)
        try:
            with pytest.raises((ValueError, RuntimeError)):
                await speakers.start(coord)
            assert not speakers.aliases
            with pytest.raises(RuntimeError):
                await speakers.announce(ROOM, ROOT, "QA")
            assert not api[-1]
        finally:
            await speakers.close()

    asyncio.run(run())


@pytest.mark.parametrize("coord", [OWNER, IDS["QA"], "z" * 26, ""])
def test_coordinator(api, coord):
    check_rejected(api, coord)


@pytest.mark.parametrize("change", [{"id": COORD}, {"is_bot": True}, {"delete_at": 1}])
def test_invalid_owner(api, change):
    api[1].update(change)
    check_rejected(api)


@pytest.mark.parametrize("case", ["actor", "members", "author", "root", "reply", "room"])
def test_drift(api, case):
    async def run():
        speakers = Speakers(SITE, OWNER, ROOMS, IDS, TOKENS)
        try:
            await speakers.start(COORD)
            me, _, parent, members, posts = api
            if case == "actor":
                me["QA"]["id"] = COORD
            elif case == "members":
                members.pop()
            elif case == "author":
                parent["user_id"] = COORD
            elif case == "root":
                parent["id"] = COORD
            elif case == "reply":
                parent["root_id"] = COORD
            with pytest.raises(RuntimeError):
                await speakers.announce(COORD if case == "room" else ROOM, ROOT, "QA")
            assert not posts
        finally:
            await speakers.close()

    asyncio.run(run())


@pytest.mark.parametrize(
    "ids,tokens,rooms",
    [
        ({}, TOKENS, ROOMS),
        (IDS, {}, ROOMS),
        (IDS, TOKENS, {}),
        (dict(IDS, QA=OWNER), TOKENS, ROOMS),
        (dict(IDS, QA=IDS["Dev"]), TOKENS, ROOMS),
        (IDS, dict(TOKENS, QA=""), ROOMS),
        (IDS, dict(TOKENS, QA=TOKENS["Dev"]), ROOMS),
        (IDS, TOKENS, {**ROOMS, ROOT: ("G", USERS - {IDS["QA"]})}),
    ],
)
def test_config(ids, tokens, rooms):
    with pytest.raises(ValueError):
        Speakers(SITE, OWNER, rooms, ids, tokens)


def test_alias_and_close(api):
    async def run():
        api[0]["QA"]["username"] = "Qa"
        speakers = Speakers(SITE, OWNER, ROOMS, IDS, TOKENS)
        try:
            await speakers.start(COORD)
            assert speakers.aliases["qa"] == "qa"
        finally:
            await speakers.close()
        assert not speakers.aliases
        with pytest.raises(RuntimeError):
            await speakers.announce(ROOM, ROOT, "QA")
        assert not api[-1]

    asyncio.run(run())


def test_speaker_aliases_are_not_an_open_mention():
    aliases = {"r-test": "research", "d.lab": "dev", "qa_lab": "qa"}
    assert command("@r-test doc", "labrobot", aliases) == ("research", "doc")
    assert command("＠D．LAB 修正", "labrobot", aliases) == ("team", "修正")
    assert command("@qa_lab 開始", "labrobot", aliases) == ("qa", "開始")
    assert command("@qa_lab @stranger 開始", "labrobot", aliases) is None
    assert command("@r-test doc", "labrobot") is None


def test_role_change_separates_private_topics_but_keeps_pause(tmp_path):
    ledger = Ledger(tmp_path / "history.db")
    path = tmp_path / "room.json"
    row = {"channel_id": ROOM, "type": "P", "members": sorted(USERS)}
    scope = Scope(SITE, OWNER, ROOM, ROOT)

    def load(**other):
        path.write_text(json.dumps({"rooms": [row], **other}))
        return Office.load(path, ledger, SITE, OWNER)

    base = load()
    base.pause(ROOM, True)
    base.bind(scope, "b" * 26, "u" * 26)
    author = load(speakers=IDS)
    assert author.paused(ROOM)
    assert not author.private(scope)
    author.bind(scope, "b" * 26, "w" * 26)
    assert load(speakers=dict(reversed(list(IDS.items())))).private(scope) == ("b" * 26, "w" * 26)
    switched = load(speakers=dict(IDS, Research=IDS["QA"], QA=IDS["Research"]))
    assert not switched.private(scope)
    assert base.private(scope) == ("b" * 26, "u" * 26)
    for bad in [
        {},
        None,
        [],
        dict(IDS, QA=OWNER),
        dict(IDS, QA="z" * 26),
        dict(IDS, Dev=IDS["QA"]),
        dict(IDS, Other="x" * 26),
    ]:
        with pytest.raises(ValueError):
            load(speakers=bad)
    with pytest.raises(ValueError):
        load(tokens=TOKENS)


def test_renamed_actor_stops_at_the_next_notice(api):
    async def run():
        speakers = Speakers(SITE, OWNER, ROOMS, IDS, TOKENS)
        try:
            await speakers.start(COORD)
            api[0]["Dev"]["username"] = "somebody_else"
            with pytest.raises(RuntimeError):
                await speakers.announce(ROOM, ROOT, "Dev")
            assert not api[-1]
        finally:
            await speakers.close()

    asyncio.run(run())


def test_service_reserves_transport_credentials_for_mattermost(monkeypatch, tmp_path):
    from ghostco import cli

    home = tmp_path / "service"
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setenv("GHOSTCO_HOME", str(home))
    monkeypatch.setenv("GHOSTCO_WORKSPACE", str(repo))
    monkeypatch.setenv("MM_OWNER_ID", OWNER)
    monkeypatch.setenv("MM_URL", SITE)
    credentials = {
        "MM_BOT_TOKEN": "fake-coordinator",
        "NEKOSHIFT_MM_BOT_TOKEN": "fake-coordinator",
        "GHOSTCO_MM_BOT_TOKEN": "fake-coordinator",
        **{f"GHOSTCO_{k.upper()}_BOT_TOKEN": v for k, v in TOKENS.items()},
    }
    for name, val in credentials.items():
        monkeypatch.setenv(name, val)
    monkeypatch.setenv("EXAMPLE_API_KEY", "model-only")
    monkeypatch.setattr(
        sys, "argv", ["ghostco", "serve", "--roster", "r", "--checks", "c", "--office", "o"]
    )
    observed = []

    async def inspect(settings, team, image, office_path, **options):
        # Check a real subprocess at the point that Playwright or Git would start.
        observed.append(
            (
                await asyncio.to_thread(
                    subprocess.run,
                    [
                        sys.executable,
                        "-c",
                        "import os,sys;print(sum(k in os.environ for k in sys.argv[1:]))",
                        *credentials,
                    ],
                    capture_output=True,
                    timeout=6,
                    check=True,
                    text=True,
                )
            ).stdout.strip()
        )
        assert os.environ["EXAMPLE_API_KEY"] == "model-only"
        assert settings.token == "fake-coordinator"
        assert options.get("speaker_tokens") == TOKENS

    monkeypatch.setattr(cli, "serve", inspect)
    assert cli.main() == 0
    assert observed == ["0"]
    assert all(os.getenv(k) == v for k, v in credentials.items())


def test_four_account_example_matches_role_mapping(tmp_path):
    config = Path(__file__).resolve().parents[1] / "examples" / "office-speakers.example.json"
    office = Office.load(config, Ledger(tmp_path / "ledger.db"), SITE, OWNER)
    assert office.speaker_ids == IDS
    assert office.rooms["c" * 26] == ("P", frozenset([OWNER, "b" * 26, *IDS.values()]))
