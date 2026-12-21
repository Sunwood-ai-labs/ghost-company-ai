"""Offline native SKILL.md sources. No executable skill or model is run."""

import os
from pathlib import Path
from threading import Thread
from unittest.mock import patch


def _check(ok, label):
    if not ok:
        raise RuntimeError(f"skills: {label}")


def _write(folder, name, body):
    target = folder / name
    target.mkdir(exist_ok=True)
    (target / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Lab instructions\n---\n{body}\n", encoding="utf-8"
    )
    return target


def _reject(action, code):
    from harness.sdk import Problem

    try:
        action()
    except Problem as error:
        _check(error.code == code, error.code)
        return error.code
    raise RuntimeError(f"skills: expected {code}")


def _run(life, folder):
    from harness_agent.memory import sources
    from harness_agent.memory.learning import parse_skill_md

    def catalog():
        return sorted(row["name"] for row in life.learning.skills())

    folder.mkdir()
    path = str(folder)
    _write(folder, "packing", "Pack by size.")
    probe = sources.test(life, path)
    names = [row["name"] for row in probe["skills"]]
    _check(probe["kind"] == "path" and names == ["packing"], "local probe")
    before = catalog()
    _check(not before and not sources.listing(life)["sources"], "probe installed a skill")
    added = sources.add(life, path)
    key = added["id"]
    _check(added["added"] == catalog() == names, "installation")
    duplicate = _reject(lambda: sources.add(life, path), "source_exists")

    _write(folder, "packing", "Changed upstream.")
    new = _write(folder, "shipping", "Ship by date.")
    program = "def shipping():\n    return 'parcel'\n"
    test = "assert shipping() == 'parcel'\n"
    (new / "program.py").write_text(program, encoding="utf-8")
    (new / "test.py").write_text(test, encoding="utf-8")
    checked = sources.test(life, key)["skills"]
    _check([row["name"] for row in checked if row["program"]] == ["shipping"], "program")
    updated = sources.update(life, key)["updated"][key]
    _check(updated == ["shipping"] and catalog() == ["packing", "shipping"], "update")
    rows = sources.listing(life)["sources"]
    _check(len(rows) == 1 and rows[0]["id"] == key and rows[0]["from"] == path, "origin")
    listed = rows[0]["skills"]
    _check([row["name"] for row in listed] == catalog(), "listing")
    _check(all(row["there"] and row["evidence"] == "proposed" for row in listed), "evidence")
    bodies = [parse_skill_md(life.learning.read_skill(name))["body"] for name in catalog()]
    _check(bodies == ["Pack by size.", "Ship by date."], "instructions changed")
    installed = life.learning.skills_root / "shipping"
    pending = installed / "program.proposed.py"
    _check(not (installed / "program.py").exists(), "program activated")
    _check(pending.read_text(encoding="utf-8") == program, "proposed program")
    _check((installed / "test.py").read_text(encoding="utf-8") == test, "test copy")

    removed = sources.remove(life, key)["skills_removed"]
    after = catalog()
    _check(removed == ["packing", "shipping"] and not after, "removal")
    _check(not sources.listing(life)["sources"] and not installed.exists(), "residue")
    missing = _reject(lambda: sources.update(life, key), "no_source")
    return {
        "probe": names,
        "after_probe": before,
        "added": added["added"],
        "duplicate": duplicate,
        "updated": updated,
        "listed": listed,
        "read_back": bodies,
        "pending_program": pending.name,
        "test_copied": True,
        "removed": removed,
        "after_remove": after,
        "missing": missing,
        "custom_steps": ["local fixture", "thread starts suppressed"],
    }


def exercise() -> dict:
    base = Path.cwd().resolve()
    if not base.name.startswith("native-skills-") or any(
        Path(os.environ[key]).resolve() != base / child
        for key, child in (("HOME", ""), ("HARNESS_HOME", "packages"), ("HARNESS_DATA", "harness"))
    ):
        raise ValueError("disposable native skills home required")

    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life

    with patch.object(Thread, "start"):
        life = Life(Identity("skills"), orient_on_start=False)
        try:
            return _run(life, base / "local-source")
        finally:
            life.chats.close()
