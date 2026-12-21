"""Exercise identity-scoped markdown and deterministic native rename recommendations."""

import os
from pathlib import Path


def _profile(identity):
    return {
        "name": identity.name,
        "avatar": identity.avatar_preset,
        "soul": (identity.directory / "SOUL.md").read_text(encoding="utf-8"),
        "owner": (identity.directory / "USER.md").read_text(encoding="utf-8"),
    }


def _recommend(identity, profile):
    from harness_agent.identity.optimize import build_recommendations

    rows = build_recommendations(
        identity_id=identity.id,
        identity_name=profile["name"],
        avatar_preset=profile["avatar"],
        soul_text=profile["soul"],
    )
    return next(row for row in rows if row["action_kind"] == "rename")


def exercise() -> dict:
    base = Path.cwd().resolve()
    if not base.name.startswith("native-persona-"):
        raise ValueError("disposable native persona home required")
    for key, child in (
        ("HOME", ""),
        ("USERPROFILE", ""),
        ("HARNESS_HOME", "packages"),
        ("HARNESS_DATA", "harness"),
    ):
        path = Path(os.environ.get(key, ""))
        if not path.is_absolute() or path.resolve() != base / child:
            raise ValueError("disposable native persona home required")

    from harness_agent.identity.presets import format_user_md, synthesize_soul
    from harness_agent.memory.state import Identity, create, write_persona_md

    def owner(name):
        return format_user_md(name, lang="en")

    quiet = synthesize_soul({"base_style": "efficient"}, lang="en")
    north = create(
        "north", display="Initial", soul=quiet, user=owner("Lead"), avatar_preset="ghost-peach"
    )
    south = create(
        "south", display="South", soul=quiet, user=owner("Editor"), avatar_preset="ghost-mint"
    )
    peer = _profile(south)
    original = _profile(north)
    if "Lead" not in original["owner"] or "high signal" not in original["soul"]:
        raise RuntimeError("initial profile missing")
    friendly = synthesize_soul({"base_style": "friendly"}, lang="en", extra_text="Name: Mira")
    write_persona_md(north.directory, "SOUL.md", friendly)
    write_persona_md(north.directory, "USER.md", owner("Captain"))
    north.rename("North")
    north.set_avatar_preset("ghost-cyan")

    identities = [Identity(key, create=False) for key in ("north", "south")]
    profiles = [_profile(i) for i in identities]
    owners = ["Captain", "Editor"]
    if profiles[1] != peer or "warm, approachable" not in profiles[0]["soul"]:
        raise RuntimeError("style change or peer isolation failed")
    for profile, name in zip(profiles, owners, strict=True):
        if [
            line for line in profile["owner"].splitlines() if line.startswith("- Preferred name:")
        ] != [owner(name)]:
            raise RuntimeError("owner readback failed")
    rows = [_recommend(i, p) for i, p in zip(identities, profiles, strict=True)]
    names = [row["recommended_value"] for row in rows]
    if names != ["Mira", "Sage"] or [_profile(i) for i in identities] != profiles:
        raise RuntimeError("unexpected rename suggestion or profile mutation")
    return {
        "names": names,
        "owners": owners,
        "display": [p["name"] for p in profiles],
        "avatars": [p["avatar"] for p in profiles],
        "peer_unchanged": profiles[1] == peer,
        "recommendations": rows,
    }
