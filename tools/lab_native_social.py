"""Offline social probes for the isolated lab_native child. No transport is started."""

import json
import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from types import SimpleNamespace

from agent_space.space import Refused
from harness_agent.memory.state import Identity
from harness_agent.places.chats import Chats
from harness_agent.places.commons import CommonsSpace
from harness_agent.places.feeds import FeedWatch
from harness_agent.places.showcase import Showcase
from harness_agent.runtime.life_chats import _LifeChatsMixin
from harness_agent.runtime.life_commons import _LifeCommonsMixin
from harness_agent.runtime.life_context import _LifeContextMixin
from harness_discord.space import DiscordSpace, Settings


def _check(ok, label):
    if not ok:
        raise AssertionError(label)


def _reject(action, reason):
    try:
        action()
    except Refused as exc:
        _check(exc.code == reason, exc.code)
    except ValueError as exc:
        _check(str(exc).startswith(reason), str(exc))
    else:
        raise AssertionError(f"accepted: {reason}")


def _channel(path):
    # Pending request is a fixture. Creating one via the gateway sends a real DM.
    settings = Settings(path)
    settings.dm = "allowlist"
    settings.pending = {"LAB": {"user": "7", "expires": time() + 600}}
    settings.save()
    adapter = DiscordSpace("", settings=Settings(path))
    adapter.self_id = "9"

    def ctx(**args):
        return SimpleNamespace(args=args, emit=adapter.space.emit)

    def incoming(mid, private=False, **extra):
        msg = dict(id=mid, channel_id="2", author={"id": "7"}, content="hello", **extra)
        if not private:
            msg["guild_id"] = "1"
        adapter._on_message(msg)

    def visible():
        view = adapter._observe(SimpleNamespace(forms=[]))
        return {
            m["message_id"] for m in view["structure"]["things"] if m["type"] == "discord.message"
        }

    incoming("before")
    incoming("denied", private=True)
    _check(not adapter.messages, "unentered or unpaired message retained")
    _reject(lambda: adapter._enter_group(ctx(group="2", mode="bad")), "discord.group_mode")
    _check(not Settings(path).groups, "invalid mode persisted")
    adapter._enter_group(ctx(group="2", mode="mention"))
    _check(Settings(path).groups == {"2": "mention"}, "group entry")
    incoming("chat")
    incoming("mention", mentions=[{"id": "9"}])
    incoming("reply", referenced_message={"id": "10", "author": {"id": "9"}})
    adapter._enter_group(ctx(group="2", mode="all"))
    incoming("all")
    incoming("all")
    events = [e["data"] for e in adapter.space.store.read() if e["type"] == "discord.message"]
    _check(
        [(e["message_id"], e["named"], e["addressed"]) for e in events]
        == [
            ("chat", False, False),
            ("mention", True, True),
            ("reply", True, True),
            ("all", False, True),
        ],
        "addressing and duplicate suppression",
    )
    adapter._pair(ctx(code="lab"))
    _reject(lambda: adapter._pair(ctx(code="LAB")), "discord.no_request")
    _check(Settings(path).paired == ["7"] and not Settings(path).pending, "pairing")
    incoming("dm", private=True)
    _check(visible() == {"chat", "mention", "reply", "all", "dm"}, "combined observation")
    adapter._leave_group(ctx(group="2"))
    _reject(lambda: adapter._leave_group(ctx(group="2")), "discord.not_entered")
    incoming("after")
    _check(visible() == {"dm"} and "msg:after" not in adapter.messages, "left group")
    adapter._unpair(ctx(user="7"))
    incoming("revoked", private=True)
    saved = Settings(path)
    _check(not saved.groups and not saved.paired, "channel reload")
    _check(not visible() and "msg:revoked" not in adapter.messages, "revoked DM")
    return {
        "group_events": len(events),
        "addressed": sum(e["addressed"] for e in events),
        "channel_refusals": 3,
        "visible_after_revocation": len(visible()),
    }


def _chats(bot):
    with Chats(bot) as chats:
        chats.ensure("main", kind="main", title="Main")
        first = chats.record("main", "channel", text="notice")
        chats.record("main", "reply", quiet=True, text="quiet")
        chats.record("main", "reply", from_owner=True, text="mine")
        _check(chats.meta("main")["unread"] == 1, "quiet and owner")
        last = chats.record("main", "reply", text="newer")
        chats.opened("main", through=first["seq"])
    with Chats(bot) as chats:
        count = chats.meta("main")["unread"]
        _check(count == 2, "newer unread preserved")
        chats.opened("main", through=last["seq"])
    with Chats(bot) as chats:
        cleared = chats.meta("main")["unread"]
        _check(cleared == 0 and len(chats.read("main")) == 4, "read cursor persisted")
    return {"unread_partial": count, "unread_full": cleared}


class _Session(_LifeChatsMixin, _LifeCommonsMixin, _LifeContextMixin):
    """Use native actions and guards without starting a Life host."""


def _showcase(author, peer):
    source = author.workspace_dir() / "sample.md"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("original", encoding="utf-8")
    session = _Session()
    session.levels = {"main": "owner", "guest": "other"}
    session.showcase_store = Showcase(author)
    with Chats(author) as chats:
        session.chats = chats
        chats.ensure("guest", kind="new", title="Guest")
        request = {"op": "publish", "title": "Snapshot", "path": source.name}
        item = session.showcase_action("main", request)["item"]
        _check(chats.meta("main")["unread"] == 0, "quiet exhibit")
        read = session.showcase_action("guest", {"op": "read", "id": item["id"]})
        _check(read["item"]["content"] == "original", "participant read")
        for op in (request, {"op": "remove", "id": item["id"]}):
            result = session.showcase_action("guest", op)
            _check(result.get("error", "").startswith("other participants cannot"), "guest write")

    source.write_text("edited", encoding="utf-8")
    key = item["id"]
    _reject(lambda: Showcase(peer).read_item(key), "no showcase item")
    _reject(lambda: Showcase(peer).remove(key), "no showcase item")
    _check(Showcase(author).read_item(key)["content"] == "original", "snapshot isolation")
    return {"other_shelf_refusals": 2, "guest_showcase_refusals": 2}


def _shared(path, author):
    items = [{"id": "old", "title": "Old"}]

    def fetch(url):
        return json.dumps({"title": "Lab", "items": items}).encode(), "application/feed+json"

    with closing(CommonsSpace(path, feed_fetcher=fetch)) as space:
        space.ensure_room("alpha")
        space.ensure_room("beta")
        owner = space.post_message(
            "alpha", "hello", sender_id="owner", sender_name="Owner", from_owner=True
        )
        peer = {"sender_id": "peer", "sender_name": "Peer"}
        _reject(
            lambda: space.post_message("beta", "reply", reply_to=owner["id"], **peer), "no message"
        )
        copy = space.post_message("alpha", "hello", **peer)
        _reject(lambda: space.feeds.subscribe("file:///invalid"), "feed URL must")
        sub = space.feeds.subscribe("https://offline.invalid/news")["subscribed"]
        _check(sub["scope"] == "shared" and sub["item_count"] == 1, "shared seed")
        due = sub["last_checked"] + sub["interval_seconds"]
        items.append({"id": "new", "title": "New"})
        _check(not space.feeds.poll(now=due - 1, force=False), "early poll")
        delta = space.feeds.poll(now=due, force=False)
        _check([d["title"] for d in delta] == ["New"], "scheduled delta")
        active, removed = [], []
        space.register_feed_listener("active", active.extend)
        space.register_feed_listener("removed", removed.extend)
        space.unregister_feed_listener("removed")
        delivered = space.emit_feed_deltas(delta)
        _check(delivered == 1 and active == delta and not removed, "private notification")

    with closing(CommonsSpace(path, feed_fetcher=fetch)) as space:
        _check(space.verify_owner_message("alpha", owner["id"]), "owner receipt")
        _check(not space.verify_owner_message("beta", owner["id"]), "wrong room")
        _check(not space.verify_owner_message("alpha", copy["id"]), "peer receipt")
        page = space.read_room("alpha", after_seq=owner["seq"])
        _check([m["id"] for m in page["messages"]] == [copy["id"]], "room cursor")
        for room in space.list_rooms():
            expected = [owner["id"], copy["id"]] if room["id"] == "alpha" else []
            rows = space.read_room(room["id"])["messages"]
            _check([m["id"] for m in rows] == expected, "unexpected room delivery")
        session = _Session()
        session.commons_space = space
        session.levels = {"main": "owner", "guest": "other"}
        session.feeds = FeedWatch(path.parent / "personal", fetcher=fetch)
        session.feeds.subscribe("https://offline.invalid/personal")
        with Chats(author) as chats:
            session.chats = chats
            for scope in ("personal", "shared"):
                listing = session.feeds_action("main", {"scope": scope})
                _check([row["scope"] for row in listing["feeds"]] == [scope], "feed scope")
            denied = session.feeds_action("guest", {"op": "unsubscribe", "id": sub["id"]})
            _check(denied.get("error", "").startswith("other participants cannot"), "guest feeds")
            news = session.feeds_action("main", {"op": "read", "scope": "shared"})["items"]
        _check(sorted(m["title"] for m in news) == ["New", "Old"], "shared reload")
        _check(not space.feeds.poll(force=True), "duplicate after reload")
    return {
        "shared_items": len(news),
        "guest_feed_refusals": 1,
        "private_deliveries": delivered,
        "feed_room_posts": 0,
        "owner_receipt_rejections": 2,
    }


def exercise() -> dict:
    with TemporaryDirectory(dir=os.environ["HARNESS_HOME"]) as folder:
        root = Path(folder)
        author, peer = (Identity(name, root=root / "bots") for name in ("author", "peer"))
        return {
            **_channel(root / "account.json"),
            **_chats(author),
            **_showcase(author, peer),
            **_shared(root / "commons", author),
        }
