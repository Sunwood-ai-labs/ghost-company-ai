"""GB-67 / GB-71. Run only inside the caller's disposable Harness home."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from harness_agent.places.commons import CommonsSpace
from harness_agent.places.world_engine import _rule_peer_co_observation


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def exercise() -> dict:
    with TemporaryDirectory(dir=os.environ["HARNESS_HOME"]) as folder:
        space = CommonsSpace(Path(folder))
        world = space.world_engine
        for actor in ("first", "seen", "behind"):
            world.sync_agent(actor)
        _require(space.read_board()["version"] == 0, "initial version")
        claim = {"claim_key": "task", "claim_if_unclaimed": True}
        won = space.update_board(actor_id="first", expected_version=0, **claim)
        _require(won["ok"] and won["version"] == 1, "first claim")
        saved = space.read_board()
        _require(saved["entries"]["task"]["claimed_by"] == "first", "owner")
        reasons = ("already_claimed", "version_mismatch")
        for version, reason in zip((1, 0), reasons, strict=True):
            rejected = space.update_board(
                actor_id="seen",
                expected_version=version,
                updates={"task": {"status": "invalid"}},
                **claim,
            )
            _require(
                rejected["ok"] is False
                and rejected["error"] == "conflict"
                and rejected["reason"] == reason
                and rejected["current_version"] == 1,
                reason,
            )
            _require(CommonsSpace(Path(folder)).read_board() == saved, "conflict wrote state")

        changed = space.update_board(
            actor_id="first",
            expected_version=1,
            updates={"task": {"status": "ready"}},
            **claim,
        )
        final = CommonsSpace(Path(folder)).read_board()
        _require(changed["ok"] and changed["version"] == final["version"] == 2, "CAS")
        task = final["entries"]["task"]
        _require(task["claimed_by"] == "first" and task["status"] == "ready", "readback")
        entity = world.get_entity("board:task")
        _require(entity.data["entry"] == task and entity.data["board_version"] == 2, "sync")
        # Replay at a fixed revision. step_rules would assign a new cursor.
        revision = world.version
        event = {
            "kind": "world.board_synced",
            "actor": task["claimed_by"],
            "board_id": entity.data["board_id"],
            "version": revision,
            "place": "commons",
            "entity_id": "board:default",
        }
        world.advance_watermark("seen", revision)
        world.advance_watermark("behind", revision - 1)
        (observation,) = _rule_peer_co_observation(world, event)
        _require(observation["target_agents"] == ["behind"], "unseen peer")
        _require(observation["skipped_superseded"] == ["seen"], "seen peer")
        world.advance_watermark("behind", revision)
        _require(_rule_peer_co_observation(world, event) == [], "duplicate observation")
        return {
            "claims": 1,
            "conflicts": len(reasons),
            "board_version": final["version"],
            "unseen_peers": len(observation["target_agents"]),
            "seen_peers": len(observation["skipped_superseded"]),
        }
