import asyncio

import pytest
from test_speakers import COORD, IDS, OWNER, ROOM, ROOMS, ROOT, SITE, TOKENS, api

from ghostco.ledger import Ledger
from ghostco.names import DEFAULT_NAMES
from ghostco.office import command, targeted
from ghostco.speakers import Speakers

mattermost_api = api


@pytest.mark.parametrize(
    "mention, role",
    [("@タクミ", "Dev"), ("＠しおり", "Research"), ("@ミオ", "QA"), ("＠D．LAB", "Dev")],
)
def test_target(mention, role):
    aliases = {**DEFAULT_NAMES.aliases, "d.lab": "dev"}
    assert targeted(f"!ask {mention} 何を頼める？", aliases) == (role, "何を頼める？")


@pytest.mark.parametrize(
    "text",
    [
        "!ask @all 質問",
        "!ask @リン 質問",
        "!ask @stranger 質問",
        "!ask @タクミ @ミオ 質問",
        "!ask @タクミ 質問 ＠たくみ",
        "!ask @タクミ !approve 12345678",
        "!ask @タクミ 質問\n!reject 12345678",
        "!ask @タクミ",
        "!ask 質問",
        "@タクミ 質問",
        "@all 質問",
    ],
)
def test_ignore(text):
    assert targeted(text, DEFAULT_NAMES.aliases) is None


def test_jobs_stay_separate():
    for mention in ("@タクミ", "@all"):
        assert command(f"{mention} 修正", "bot", DEFAULT_NAMES.aliases) == ("team", "修正")
    assert command("!ask @タクミ 質問", "bot", DEFAULT_NAMES.aliases) is None


@pytest.mark.parametrize("role", IDS)
def test_guide(mattermost_api, role):
    async def run():
        speakers = Speakers(SITE, OWNER, ROOMS, IDS, TOKENS)
        try:
            with pytest.raises(RuntimeError):
                await speakers.answer(role, ROOM, ROOT)
            await speakers.start(COORD)
            with pytest.raises(ValueError):
                await speakers.answer("team", ROOM, ROOT)
            await speakers.answer(role, ROOM, ROOT)
            [(actor, payload)] = mattermost_api[-1]
            assert actor == role
            assert payload["channel_id"] == ROOM and payload["root_id"] == ROOT
            assert payload["props"] == {"ghostco_role": role}
            text = payload["message"]
            assert DEFAULT_NAMES.label(role) in text and "依頼例" in text and "DM" in text
            assert "private" not in text and "@" not in text
        finally:
            await speakers.close()

    asyncio.run(run())


@pytest.mark.parametrize("author", ["x" * 26, IDS["Dev"], COORD])
def test_reject_non_owner_root(mattermost_api, author):
    async def run():
        speakers = Speakers(SITE, OWNER, ROOMS, IDS, TOKENS)
        try:
            await speakers.start(COORD)
            mattermost_api[2]["user_id"] = author
            with pytest.raises(RuntimeError):
                await speakers.answer("Dev", ROOM, ROOT)
            assert not mattermost_api[-1]
        finally:
            await speakers.close()

    asyncio.run(run())


def test_claim_survives_reopen(tmp_path):
    path = tmp_path / "ledger.db"
    assert Ledger(path).import_posts(SITE, OWNER, [ROOT]) == 1
    assert Ledger(path).import_posts(SITE, OWNER, [ROOT]) == 0
