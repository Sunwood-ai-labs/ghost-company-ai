"""Offline Behavior Tree checks for the pinned native lab, using its Git-free backend."""

import json
import os
import sys
from contextlib import closing
from pathlib import Path
from threading import Thread
from unittest.mock import patch


def _check(condition, detail):
    if not condition:
        raise RuntimeError(f"native tree: {detail}")


def _select(tree, event):
    choice = tree.judge({"event": event, "facts": {}}, record_use=False)
    return choice["node"] if choice else None


def _reactions(tree):
    events = {
        "named": {"kind": "qq.message", "addressed": True, "data": {"text": "hello"}},
        "failed": {"kind": "asp.outcome", "end": "failed"},
        "unknown": {"kind": "asp.outcome", "end": "unknown"},
        "approval": {"kind": "approval.waiting"},
    }
    selected = {}
    for key, event in events.items():
        name = {
            "named": "named",
            "failed": "action_failed",
            "unknown": "action_failed",
            "approval": "approval_waiting",
        }[key]
        _check(_select(tree, event) == name, key)
        tree.enable(name, False)
        _check(_select(tree, event) is None, f"disabled {key}")
        tree.enable(name, True)
        selected[key] = _select(tree, event)
        _check(selected[key] == name, f"reactivated {key}")
    tree.add(
        "low_battery",
        {"fact": "battery", "below": 20},
        {"stop": True, "remind": "plug in"},
        before="named",
        authority="owner",
    )
    held = set()
    stops = []
    for battery in (15, 15, 50, 15):
        decision = tree.judge_situation({"facts": {"battery": battery}}, held)
        stops.append(decision["node"] if decision else None)
    _check(stops == ["low_battery", None, None, "low_battery"], "situation rearming")
    addressed = tree.judge({"event": events["named"], "facts": {"battery": 15}})
    _check(addressed["node"] == "named", "situation shadowed direct message")
    return selected, stops


def _tree():
    from harness_agent.memory.state import Identity
    from harness_agent.tree.migration import doctor
    from harness_agent.tree.reactions import FORMAT, Tree
    from harness_agent.tree.share import apply_import, export_subtree

    identity = Identity("tree")
    legacy = {
        "name": "lab_legacy",
        "when": {"event": "lab.before"},
        "do": {"nothing": True},
        "source": "learned",
        "evidence": "effective",
        "enabled": True,
        "under": "learned_reactive",
        "uses": 7,
        "done": 7,
    }
    (identity.directory / "reactions.json").write_text(
        json.dumps({"format": 2, "nodes": [legacy]}), encoding="utf-8"
    )
    tree = Tree(identity)
    report = doctor(identity)
    _check(report["ok"] and not report["git_enabled"], "doctor")
    _check(report["tree_format"] == FORMAT and not report["missing_planes"], "migration")
    before = tree.node("lab_legacy")
    _check(before["parent"] == "dispatch" and before["uses"] == 7, "legacy counters")
    reactions, stops = _reactions(tree)
    old, new = {"kind": "lab.before"}, {"kind": "lab.after"}
    _check(_select(tree, old) == "lab_legacy", "original trigger")
    tree.edit("lab_legacy", when={"event": new["kind"]}, authority="owner")
    tree.add(
        "lab_other", {"event": "lab.other"}, {"nothing": True}, parent="dispatch", authority="owner"
    )
    tree = Tree(identity)
    _check(_select(tree, old) is None and _select(tree, new) == "lab_legacy", "edited trigger")
    tree.restore_node_snapshot("lab_legacy", before)
    tree = Tree(identity)
    _check(_select(tree, old) == "lab_legacy" and _select(tree, new) is None, "restore")
    _check(_select(tree, {"kind": "lab.other"}) == "lab_other", "unrelated edit")
    try:
        tree.restore_node_snapshot("root", None)
    except ValueError as error:
        _check("hard invariant" in str(error), str(error))
    else:
        raise RuntimeError("root deletion accepted")

    bundle = export_subtree(identity, root_node="lab_other")
    target = Identity("recipient")
    apply_import(target, bundle=bundle, target_parent="dispatch")
    received = Tree(target)
    _check(received.node("lab_legacy") is None, "subtree scope")
    imported = _select(received, {"kind": "lab.other"})
    _check(imported == "lab_other", "imported trigger")
    return {
        "tree_format": report["tree_format"],
        "planes": report["planes"],
        "reactions": reactions,
        "situation": stops,
        "restored": _select(tree, old),
        "imported": imported,
    }


_DOMAIN = """\
domain "lab"
typedef Item: object
feature ready(x: Item) -> bool
controller prepare(x: Item)
behavior setup_item(x: Item):
    goal: ready(x)
    body:
        do prepare(x)
        commit
    eff:
        ready(x) = true
"""


def _cdl():
    from harness_agent.memory.state import Identity
    from harness_agent.tree.cdl_codec import export_cdl, import_cdl, validate_cdl

    invalid = validate_cdl(_DOMAIN.replace("do prepare", "do missing"))
    _check(not invalid.ok and invalid.errors, "unknown controller accepted")
    _check(invalid.errors[0].code == "E_UNKNOWN_CONTROLLER", "CDL diagnostic")
    _check(validate_cdl(_DOMAIN).ok, "source CDL")
    source = _DOMAIN
    exports = []
    for name in ("first", "second"):
        identity = Identity(name)
        _check(import_cdl(source, identity=identity)["ok"], "CDL import")
        source = export_cdl(identity=identity)
        parsed = validate_cdl(source)
        _check(parsed.ok, parsed.errors)
        _check([b.name for b in parsed.program.behaviors] == ["setup_item"], "behavior")
        exports.append(source)
    _check(exports[0] == exports[1], "CDL round trip")
    return {"cdl_exports": len(exports), "invalid_cdl": invalid.errors[0].code}


def _policy():
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life

    identity = Identity("policy")
    folder = Path.cwd() / "sample"
    folder.mkdir()
    life = Life(identity, orient_on_start=False)
    with closing(life.chats):
        life.connect("folder", id="sample", title="Sample", folder=str(folder))
        for _ in range(3):
            life.compiler.trace.append(
                {
                    "chat": "place-sample",
                    "place": "sample",
                    "place_kind": "folder",
                    "trigger_node": "unhandled_world",
                    "event_kind": "folder.changed",
                    "scope": "world",
                    "addressed": False,
                    "decision": "silent_done",
                }
            )
        identity.set_setting("mode", "frozen", "learning")
        frozen = life.compiler.distill()
        _check(frozen["frozen"] and not frozen["compiled"], "frozen")
        identity.set_setting("mode", "review_first", "learning")
        result = life.compiler.distill()
        _check(len(result["compiled"]) == 1, result)
        node = life.tree.node(result["compiled"][0])
        _check(not node["enabled"] and node["do"] == {"nothing": True}, "review required")
        _check(node["order"] < life.tree.node("paced_own")["order"], "priority")
        from harness_agent.tree.reactions import Tree

        saved = Tree(identity).node(node["name"])
        _check(saved["parent"] == "awake_own" and not saved["enabled"], "persisted policy")
        return {"policy": saved["name"], "enabled": saved["enabled"]}


def exercise() -> dict:
    for key in ("HOME", "USERPROFILE", "HARNESS_HOME", "HARNESS_DATA"):
        path = Path(os.environ.get(key, ""))
        if not path.is_absolute() or not path.resolve().is_relative_to(Path.cwd()):
            raise ValueError("disposable native lab required")
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise ValueError("isolated native child required")

    from harness_agent.tree.tree_git import git_available

    _check(not git_available(), "Git must be absent")
    with patch.object(Thread, "start"):
        return {**_tree(), **_cdl(), **_policy()}
