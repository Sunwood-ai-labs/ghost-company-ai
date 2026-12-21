"""Offline probes for The Harness 0.93.0. Caller supplies a fresh isolated home."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from harness_agent.memory.state import Identity
from harness_agent.memory.task_board import OutboxTransitionError, TaskBoard, TaskStaleError
from harness_agent.places.commons import CommonsFileConflict, CommonsSpace
from harness_agent.places.showcase import Showcase
from harness_agent.tree.reactions import holds
from harness_agent.tree.tree_git import COMMONS_SIDEBAR_QUIET_NODE


def _check(condition, operation):
    if not condition:
        raise RuntimeError(f"Commons probe failed: {operation}")


def _board(bot):
    # This is the identity task board, not a Commons board.
    board = TaskBoard(bot)
    other = TaskBoard(bot)
    first = board.upsert(task_name="review", audience="room:lab")
    key = first["task_id"]
    version = first["version"]
    current = board.update(key, expected_version=version, last_progress="ready")
    try:
        other.update(key, expected_version=version, last_progress="lost")
    except TaskStaleError as exc:
        _check(exc.current_version == version + 1 == current["version"], "task version")
    else:
        raise RuntimeError("stale task update accepted")
    _check(other.get(key)["last_progress"] == "ready", "task readback")
    step = board.outbox.claim(key, 1, idempotent=False)
    _check(step["state"] == "claimed", "first claim")
    try:
        other.outbox.claim(key, 1, idempotent=False)
    except OutboxTransitionError as exc:
        _check(exc.reason == "non_idempotent_claim_interrupted", "duplicate step")
    else:
        raise RuntimeError("duplicate non-idempotent step accepted")
    return {"task_version_conflicts": 1, "outbox_duplicate_refusals": 1}


def _files(space, a, b):
    name = "notes/brief.md"
    space.write_file(name, "one", **a)
    before = space.read_file(name)
    space.write_file(name, "+two", append=True, expected_sha=before["sha256"], **b)
    after = space.read_file(name)
    _check(after["content"] == "one+two", "append")
    rejected = 0
    for sha, reason in [(None, "expected_sha_required"), (before["sha256"], "sha_mismatch")]:
        try:
            space.write_file(name, "lost", expected_sha=sha, **a)
        except CommonsFileConflict as exc:
            _check(exc.reason == reason and exc.current_sha == after["sha256"], "file conflict")
            rejected += 1
        else:
            raise RuntimeError("invalid overwrite accepted")
        _check(space.read_file(name)["content"] == "one+two", "preserved file")
    space.write_file(name, "final", expected_sha=after["sha256"], **a)
    _check(space.read_file(name)["content"] == "final", "overwrite")
    return {"file_refusals": rejected, "file_writes": 3}


def _rooms(space, a, b):
    room = "lab"
    space.ensure_room(room, "Lab")
    space.ensure_room("side", "Side")
    for actor in (a, b):
        space.register_member(actor["sender_id"], actor["sender_name"], presence="here")

    def presence(slug):
        return next(m["presence"] for m in space.members(room=slug) if m["id"] == a["sender_id"])

    space.set_room_presence(room, a["sender_id"], "Amber", "away")
    _check(presence(room) == "away" and presence("side") == "here", "local presence")
    space.set_room_presence(room, a["sender_id"], "Amber", None)
    _check(presence(room) == "here", "clear presence")
    owner = space.post_message(
        room, "@all begin", sender_id="owner", sender_name="Owner", from_owner=True
    )
    _check(owner["mentions"] == ["all"] and owner["from_owner"], "owner broadcast")
    msg = space.post_message(room, "@probe-b check", **a)
    reply = space.post_message(room, "ready", reply_to=msg["id"], **b)
    _check(reply["reply_preview"]["sender"] == a["sender_id"], "reply target")

    def counts():
        state = space.room_relay_state(room, identity_id=a["sender_id"], identity_name="Amber")
        return state["new_after_me"], state["addressed_after_me"]

    _check(counts() == (1, 1), "reply counts")
    space.add_reaction(room, "👍", message_id=reply["id"], **a)
    _check(counts() == (0, 0), "reaction baseline")
    space.post_message(room, "update", **b)
    named = space.post_message(room, "@Amber review", **b)
    _check(counts() == (2, 1), "addressed counts")
    rows = space.read_room(room)["messages"]
    _check(
        len(rows) == 5
        and rows[2]["reply_to"] == msg["id"]
        and rows[2]["reactions"][0]["sender"] == a["sender_id"],
        "history",
    )
    _check(
        msg["mentions"] == [b["sender_id"]] and named["mentions"] == [a["sender_id"]],
        "ID and display name",
    )
    node = COMMONS_SIDEBAR_QUIET_NODE
    _check(node["do"] == {"nothing": True}, "quiet action")
    for actor, quiet in [(a, True), (b, False)]:
        view = {
            "event": {"kind": "commons.message", "place": "commons", "data": msg},
            "facts": {"room_addressed_other": actor["sender_id"] not in msg["mentions"]},
        }
        _check(holds(node["when"], view) is quiet, "quiet condition")
    space.rename_room(room, "Renamed")
    _check(space.read_room(room)["room"]["title"] == "Renamed", "rename")
    space.delete_room(room)
    ids = {row["id"] for row in space.list_rooms()}
    _check(room not in ids and "side" in ids, "room deletion")
    return {
        "messages": len(rows),
        "reactions": len(rows[2]["reactions"]),
        "new_after_reaction": 2,
        "addressed_after_reaction": 1,
        "quiet_condition_cases": 2,
    }


def _showcase(bot):
    shelf = Showcase(bot)
    key = shelf.publish(title="Sample", content="piece")["id"]
    _check([row["id"] for row in Showcase(bot).list()] == [key], "exhibit list")
    _check(shelf.read_item(key)["content"] == "piece", "exhibit content")
    shelf.remove(key)
    _check(not Showcase(bot).list(), "exhibit removal")
    return {"showcase_items": 1}


# All payloads are fixtures. No URL is opened.
_PAYLOADS = {
    "rss": (
        b"<rss version='2.0'><channel><title>Lab</title><item><title>Entry</title><guid>r1</guid></item></channel></rss>",
        "application/rss+xml",
    ),
    "atom": (
        b"<feed xmlns='http://www.w3.org/2005/Atom'><title>Lab</title><entry><title>Entry</title><id>a1</id></entry></feed>",
        "application/atom+xml",
    ),
    "json": (
        b'{"title":"Lab","items":[{"id":"j1","title":"Entry","content_text":"Body"}]}',
        "application/feed+json",
    ),
    "html": (
        b"<html><head><title>Entry</title></head><body><main>Body</main></body></html>",
        "text/html",
    ),
}


def _fetch_fixture(url):
    return _PAYLOADS[url.rsplit("/", 1)[-1]]


def _feeds(feeds):
    count = 0
    for kind in _PAYLOADS:
        url = f"https://offline.invalid/{kind}"
        key = feeds.subscribe(url, seed_existing=False)["subscribed"]["id"]
        news = feeds.poll(key, force=True)
        _check(len(news) == 1 and news[0]["source_type"] == kind, f"{kind} poll")
        rows = feeds.read_items(key)
        _check(len(rows) == 1 and rows[0]["title"] == "Entry", f"{kind} read")
        _check(not feeds.poll(key, force=True), f"{kind} deduplication")
        feeds.unsubscribe(key)
        _check(not feeds.list(), f"{kind} unsubscribe")
        count += 1
    return {"offline_feed_formats": count}


def exercise() -> dict:
    data = Path(os.environ["HARNESS_DATA"])
    data.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=data) as temp:
        root = Path(temp)
        bots = [Identity(name, root=root / "bots") for name in ("probe-a", "probe-b")]
        a, b = [
            {"sender_id": bot.id, "sender_name": name}
            for bot, name in zip(bots, ("Amber", "Blue"), strict=True)
        ]
        space = CommonsSpace(root / "commons", feed_fetcher=_fetch_fixture)
        try:
            return {
                "bots": len(bots),
                **_rooms(space, a, b),
                **_files(space, a, b),
                **_board(bots[0]),
                **_showcase(bots[1]),
                **_feeds(space.feeds),
            }
        finally:
            space.close()
