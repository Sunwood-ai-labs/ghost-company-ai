"""Offline checks for The Harness 0.93.0 in a disposable interpreter and home."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory


def _check(ok, stage):
    if not ok:
        raise RuntimeError(f"native learning check failed at {stage}")


def _reject(call, reason):
    try:
        call()
    except ValueError as exc:
        if reason in str(exc):
            return
        raise
    raise RuntimeError(f"expected rejection for {reason}")


def _skills(base):
    from harness.runtime.execution.skills import guides, load_skills

    folder = base / "catalog" / "sample"
    folder.mkdir(parents=True)
    page = folder / "SKILL.md"
    page.write_text("Synthetic guide", encoding="utf-8")
    manifest = folder / "skill.toml"
    body = (
        'name="sample"\nembodiments=["*"]\nmixin="sample:Sample"\n'
        'exports=["sample_action"]\n[guides.sample_page]\n'
        'file="SKILL.md"\nbefore=["sample_action"]\n'
    )
    manifest.write_text("unknown=true\n" + body, encoding="utf-8")
    _reject(lambda: load_skills(folder.parent), "unknown keys")
    manifest.write_text(body, encoding="utf-8")
    catalog = load_skills(folder.parent)
    _check(list(catalog) == ["sample"], "catalog")
    path, before = guides(["sample"], folder.parent)["sample_page"]
    _check(path == page and before == ("sample_action",), "guide mapping")
    _check(path.read_text(encoding="utf-8") == "Synthetic guide", "guide contents")
    return {"catalog_skills": len(catalog), "manifest_rejections": 1}


def _library(base):
    from harness.runtime.learning.learner import Learner, admission, candidate, settings
    from harness.runtime.learning.library import Library, Revision

    options = {"learn": "on", "replay": True}
    _check(settings(options)["replay"] and settings(None)["learn"] == "off", "settings")
    _check(admission({"physical": True}, "own_test") == "fixture", "physical guard")
    _reject(lambda: candidate("skill", "sample", "def broken("), "does not parse")
    folder = base / "library"
    db = Learner(folder, options, create=True)
    db.admit(candidate("note", "hint", "Synthetic hint", origin="hand"), "proposed")
    _check("Synthetic hint" in Library(folder).notes(), "note reuse")
    baseline = db.version()
    first = candidate(
        "skill", "sample", "def sample(): return 1", "assert sample() == 1", origin="hand"
    )
    key = first.key
    queued = db.admit(first, "proposed", pending=True)
    row = db.read("skill", "sample")
    _check(not queued["admitted"] and row["waiting"] and db.version() == baseline, "pending")
    _reject(lambda: db.admit(first, "proposed", expected="stale"), "pending proposal changed")
    accepted = db.admit(db.candidate_from(key, pending=True), "proposed", expected=row["revision"])
    original = db.version()
    _check(accepted["admitted"] and original != baseline, "admission")
    old = db.read("skill", "sample")
    _check(not old["waiting"] and old["test"] == first.test, "stored test")
    db.admit(
        candidate(
            "skill", "sample", "def sample(): return 2", "assert sample() == 2", origin="hand"
        ),
        "proposed",
    )
    _check(db.version() not in (baseline, original), "replacement")
    saved = Revision.read(folder, old["revision"])
    restored = candidate(
        "skill", "sample", saved.source.decode(), saved.test.decode(), origin="hand"
    )
    db.admit(restored, "proposed")
    _check(Learner(folder).read("skill", "sample") == old and db.version() == original, "restore")
    db.remove(key)
    _check(db.version() == baseline, "remove")

    # Synthetic proof metadata and use outcomes only. No skill or test is executed.
    trial = candidate("skill", "trial", "def trial(): return 0", "assert trial() == 0")
    revision = trial.revision().revision
    proof = {"revision": revision, "conditions": {"method": "own_test", "synthetic": True}}
    _reject(
        lambda: db.admit(trial, "provisional", proof={**proof, "revision": "wrong"}),
        "verification proof does not cover",
    )
    db.admit(trial, "provisional", proof=proof)
    failures = [(False, "synthetic")] * 2
    _check(db.record_uses(trial.key, failures, revision=revision, run="a") == 2, "uses")
    _check(db.record_uses(trial.key, failures, revision=revision, run="a") == 0, "dedup")
    _check(not db.demoted and db.version() != baseline, "before demotion")
    db.record_uses(trial.key, failures[:1], revision=revision, run="b")
    _check(len(db.demoted) == 1 and db.version() == baseline, "demotion")
    _check(db.read("skill", "trial")["waiting"], "returned to queue")
    return {
        "notes_reused": 1,
        "skill_revisions": 2,
        "restores": 1,
        "stale_rejections": 1,
        "syntax_rejections": 1,
        "synthetic_failed_uses": 3,
        "demotions": len(db.demoted),
    }


def _branches(base):
    from harness.core.episodes import read_records
    from harness.runtime.reactive.tree import Reflexes

    def build():
        tree = Reflexes(0.5)
        tree.set("open", lambda state: state["open"], "NORMAL")
        tree.set("urgent", lambda state: state["urgent"], "stop", under="open")
        tree.start()
        return tree

    def choose(tree, state):
        node = tree.select(state)
        return node.name if node else None

    states = [
        {"open": False, "urgent": True},
        {"open": True, "urgent": False},
        {"open": True, "urgent": True},
    ]
    tree = build()
    choices = [choose(tree, state) for state in states]
    _check(choices == [None, "open", "urgent"], "branch order")
    _check(tree.path("urgent") == ["open", "urgent"], "path")
    _check(tree.evaluate(states[0]) is None, "parent gate")
    _check(tree.evaluate(states[2]) is tree.nodes["urgent"], "stop selection")
    tree.stop("urgent")
    _check(choose(tree, states[-1]) == "open", "disabled child")
    tree.start("urgent")
    _check(choose(tree, states[-1]) == "urgent", "enabled child")
    rows = [{"seq": i, "state": state, "choice": choices[i]} for i, state in enumerate(states)]
    (base / "events.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    records = read_records(base)
    _check(records == rows and read_records(base, after=0) == rows[1:], "trace")
    replay = build()
    _check([choose(replay, row["state"]) for row in records] == choices, "reselection")
    return {"tree_nodes": len(tree.nodes), "trace_records_reselected": len(records)}


def exercise() -> dict:
    """Caller supplies a fresh isolated home, data directory and working directory."""
    for name in ("HARNESS_HOME", "HARNESS_DATA", "HOME", "USERPROFILE"):
        _check(bool(os.environ.get(name)), "missing isolation variable")
    home = Path(os.environ["HARNESS_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=home, prefix="learn-") as tmp:
        base = Path(tmp)
        return {**_skills(base), **_library(base), **_branches(base)}
