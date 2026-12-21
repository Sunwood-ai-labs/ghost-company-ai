"""Exercise repository commands through an authenticated owner's DM."""

import asyncio
import json
import re
from unittest.mock import AsyncMock, patch

import pytest

from ghostco import forge, forge_client, forge_config, forge_links
from ghostco.config import Settings
from ghostco.forge_client import Snapshot
from ghostco.forge_config import Repository
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Mattermost, Post
from ghostco.router import Router

TARGET = Repository("kit", "gitea", "http://127.0.0.1:3188", "lab/project", "GHOSTCO_FORGE_KIT")
DM = Scope("site", "owner", "dm", "thread")
OTHER = Scope("site", "owner", "dm", "other")
PAIR = "!repo link kit issue 1 pr 2"
BEFORE = Snapshot(37, "open", "open", "a" * 40, "failure")
AFTER = Snapshot(37, "closed", "merged", "b" * 40, "none")


def send(home, text, scope=DM):
    return asyncio.run(forge.respond(home, scope, text, {TARGET: "test-key"}))


def test_bind_refresh_original_head_and_remove(tmp_path):
    forge_config.add(tmp_path, TARGET)
    with patch.object(forge_client, "fetch", side_effect=[BEFORE, AFTER]) as read:
        assert "kit" in send(tmp_path, "!repo").ja
        assert "未登録" in send(tmp_path, "!repo link nope issue 3").ja
        assert read.await_count == 0
        first = send(tmp_path, PAIR)
        read.assert_awaited_once_with(TARGET, 1, 2, "test-key")
        assert first.layout == "repository" and "失敗" in first.ja
        assert send(tmp_path, PAIR).layout == "warning"
        assert send(tmp_path, "!repo", OTHER).layout == "help"
        assert send(tmp_path, "!repo list").layout == "help"
        fresh = send(tmp_path, "!repo")
        assert "検査なし" in fresh.ja and "merged" in fresh.en.lower()
        assert read.await_count == 2
        assert "test-key" not in str(fresh)
        for body in (fresh.ja, fresh.en):
            assert re.findall(r"`([^`]+)`", body)[:5] == [
                "lab/project",
                "#1",
                "#2",
                "b" * 12,
                "a" * 12,
            ]
        assert json.loads(fresh.repository.payload()) == {
            "provider": "gitea",
            "base": TARGET.base_url,
            "repo": "lab/project",
            "issue": 1,
            "pr": 2,
            "head": "b" * 40,
            "original": "a" * 40,
        }
        assert forge_links.read(tmp_path, DM).head == "a" * 40
        forge_config.remove(tmp_path, "kit")
        assert send(tmp_path, "!repo").layout == "warning"
        assert "解除" in send(tmp_path, "!repo unlink").ja
        assert forge_links.read(tmp_path, DM) is None


@pytest.mark.parametrize(
    "text",
    [
        "!repo link kit",
        "!repo link https://example.com issue 1",
        "!repo link kit issue 0",
        "!repo link kit issue 01",
        "!repo link kit pr 3 issue 4",
        "!repo link kit pr 1 extra",
        "!repo link kit issue 3 pr 3",
        "!repo link kit pr 9999999999",
        "!repo link kit pr 4\n!stop",
        "!repo link kit issue ３",
        "!repo unlink all",
    ],
)
def test_invalid_never_calls_remote(tmp_path, text):
    forge_config.add(tmp_path, TARGET)
    with patch.object(forge_client, "fetch") as read:
        assert send(tmp_path, text).layout == "warning"
        read.assert_not_called()
    assert forge_links.read(tmp_path, DM) is None


def test_local_retarget_and_upstream_replacement(tmp_path):
    forge_config.add(tmp_path, TARGET)
    with patch.object(
        forge_client,
        "fetch",
        side_effect=[BEFORE, Snapshot(39, "open", "open", "d" * 40, "success")],
    ) as read:
        send(tmp_path, PAIR)
        assert send(tmp_path, "!repo").layout == "warning"
        forge_config.remove(tmp_path, "kit")
        forge_config.add(tmp_path, Repository("kit", "github", "https://github.com", "lab/other"))
        assert send(tmp_path, "!repo").layout == "warning"
        assert read.await_count == 2
    assert forge_links.read(tmp_path, DM).repo_id == 37


def test_no_binding_on_changed_registration_or_failed_request(tmp_path):
    forge_config.add(tmp_path, TARGET)

    async def changed(*args):
        forge_config.remove(tmp_path, "kit")
        return BEFORE

    with patch.object(forge_client, "fetch", side_effect=[forge_client.Unavailable("secret text")]):
        failure = send(tmp_path, PAIR)
        assert "secret" not in str(failure) and failure.layout == "warning"
    with patch.object(forge_client, "fetch", side_effect=changed):
        assert send(tmp_path, PAIR).layout == "warning"
    assert forge_links.read(tmp_path, DM) is None


@pytest.mark.parametrize(
    ("command", "row"),
    [
        ("issue 1", Snapshot(4, issue="open")),
        ("pr 2", Snapshot(4, pr="open", head="a" * 40, checks="unknown")),
    ],
)
def test_either_side(tmp_path, command, row):
    forge_config.add(tmp_path, TARGET)
    with patch.object(forge_client, "fetch", return_value=row):
        result = send(tmp_path, "!repo link kit " + command)
    data = json.loads(result.repository.payload())
    assert (data["issue"] is None) != (data["pr"] is None)
    assert ("#2" in result.ja) == bool(row.pr)
    assert ("#1" in result.en) == bool(row.issue)
    assert "成功" not in result.ja


def test_receiver_posts_only_to_owner_without_running_a_job(tmp_path):
    async def run():
        cfg = Settings(tmp_path, tmp_path / "work", "site", "owner", "")
        ledger = Ledger(cfg.ledger)
        forge_config.add(tmp_path, TARGET)
        mm = Mattermost("https://example.test", "u" * 26, "token")
        mm.send = AsyncMock()
        router = Router(cfg, ledger, None, None, mm, repository_keys={TARGET: "test-key"})
        post = Post("unique", "dm", "thread", PAIR)
        try:
            with patch.object(forge_client, "fetch", return_value=BEFORE) as read:
                await router.handle(post)
                await router.handle(post)
                await asyncio.wait_for(asyncio.gather(*router.repository_tasks.values()), 3)
                read.assert_awaited_once_with(TARGET, 1, 2, "test-key")
            mm.send.assert_awaited_once()
            assert mm.send.await_args.args[:2] == ("dm", "thread")
            assert mm.send.await_args.args[2].layout == "repository"
            assert ledger.latest(DM) is None and router.active is None
        finally:
            await router.close()
            await mm.close()

    asyncio.run(run())


def test_lookup_never_blocks_stop_or_duplicates_and_close_cancels_it(tmp_path):
    async def run():
        cfg = Settings(tmp_path, tmp_path / "work", "site", "owner", "")
        ledger = Ledger(cfg.ledger)
        forge_config.add(tmp_path, TARGET)
        mm = Mattermost("https://example.test", "u" * 26, "token")
        mm.send = AsyncMock()
        router = Router(cfg, ledger, None, None, mm)
        running = asyncio.Event()
        stopped = asyncio.Event()

        async def slow(*args):
            running.set()
            try:
                await asyncio.wait_for(asyncio.Event().wait(), 3)
            finally:
                stopped.set()

        with patch.object(forge_client, "fetch", side_effect=slow) as read:
            try:
                await asyncio.wait_for(router.handle(Post("first", "dm", "thread", PAIR)), 1)
                await asyncio.wait_for(running.wait(), 1)
                await router.handle(Post("second", "dm", "thread", "!repo"))
                assert mm.send.await_args.args[2] == forge.BUSY
                await asyncio.wait_for(router.handle(Post("control", "dm", "thread", "!stop")), 1)
                assert mm.send.await_count == 2 and not stopped.is_set()
                read.assert_awaited_once()
            finally:
                await router.close()
                await mm.close()
        assert stopped.is_set() and not router.repository_tasks
        assert forge_links.read(tmp_path, DM) is None

    asyncio.run(run())


def test_directory_fits_and_brief_metadata_is_private(tmp_path):
    from ghostco.briefs import Brief

    for index in range(8):
        forge_config.add(
            tmp_path,
            Repository(
                "kit-" + str(index) + "a" * 19,
                "github",
                "https://github.com",
                "a" * 100 + "/" + "b" * 100,
            ),
        )
    directory = send(tmp_path, "!repo list")
    assert directory.layout == "help" and directory.en.count("GitHub") == 8
    with pytest.raises(ValueError):
        Brief("**確認**", "**Linked**", "repository")


def test_real_transport_serialization_has_no_grants_or_credentials(tmp_path):
    async def run():
        forge_config.add(tmp_path, TARGET)
        mm = Mattermost("https://example.test", "u" * 26, "token")
        mm.check_owner = AsyncMock(return_value="en")
        mm._private_target = AsyncMock()
        mm._deliver = AsyncMock()
        try:
            with patch.object(forge_client, "fetch", return_value=BEFORE):
                result = await forge.respond(tmp_path, DM, PAIR, {TARGET: "private-value"})
            await mm.send("dm", "thread", result)
            channel, root, message, props = mm._deliver.await_args.args
            assert (channel, root, message) == ("dm", "thread", result.en)
            assert set(props) == {
                "ghostco_reader",
                "ghostco_lang",
                "ghostco_alt",
                "ghostco_brief",
                "ghostco_repository",
            }
            assert props["ghostco_reader"] == "u" * 26 and props["ghostco_alt"] == result.ja
            assert props["ghostco_brief"] == "repository"
            assert "private-value" not in str(props) and TARGET.token_env not in str(props)
            assert json.loads(props["ghostco_repository"])["original"] == BEFORE.head
            for kwargs in ({"approval": True}, {"kind": "details"}, {"files": (object(),)}):
                with pytest.raises(ValueError):
                    await mm.send("dm", "thread", result, **kwargs)
            mm._deliver.assert_awaited_once()
        finally:
            await mm.close()

    asyncio.run(run())
