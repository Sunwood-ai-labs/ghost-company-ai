"""Exercise native T_min Git history and learner revisions in a fresh offline lab."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch


def _check(ok, stage):
    if not ok:
        raise RuntimeError(f"native history: {stage}")


def _deny(*args, **kwargs):
    raise RuntimeError("network disabled in history lab")


def _tree_history(git, paths):
    def snapshot(path):
        repo = git.TreeGitRepo(path)
        _check(repo.is_repo() and repo.status()["clean"], "clean repository")
        return repo.log(), git.load_nodes_from_dir(path)

    for path in paths:
        path.mkdir(parents=True)
        git._run_git(path, "init", "-q", "-b", "t_min")
        git.write_manifest(path)
        for node in git.T_MIN_NODES:
            git.write_node_file(path, node)
        git.TreeGitRepo(path).commit_all(f"Save {path.parent.name} T_min")

    target, peer = paths
    untouched = snapshot(peer)
    initial, original = snapshot(target)
    repo = git.TreeGitRepo(target)
    node = original[1]["named"]
    changed = {**node, "order": node["order"] + 1}
    git.write_node_file(target, changed)
    change = repo.commit_all("Change named priority")
    history, edited = snapshot(target)
    _check(edited[1]["named"] == changed and history[1:] == initial, "persisted priority")
    _check(history[0]["sha"] == change and "order" in repo.commit_diff(change), "Git diff")
    _check(snapshot(peer) == untouched, "peer after edit")
    reverted = repo.revert(change)
    log, restored = snapshot(target)
    shas = [entry["sha"] for entry in log]
    _check(shas == [reverted["head"], change, initial[0]["sha"]], "Git history")
    _check(restored == original and snapshot(peer) == untouched, "tree rollback and peer")
    stages = _migration(target)
    _check(snapshot(peer) == untouched and snapshot(target)[0] == log, "migration isolation")
    return {
        "schema": stages,
        "commits": shas,
        "order": [node["order"], changed["order"], restored[1]["named"]["order"]],
    }


def _migration(path):
    from harness_agent.memory.state import Identity
    from harness_agent.tree import migration, tree_git

    identity = Identity(path.parent.name, root=path.parent.parent)

    def files():
        return {
            p.name: p.read_bytes()
            for p in [path / "manifest.json", *(path / "nodes").glob("*.json")]
        }

    before = files()
    head = tree_git.TreeGitRepo(path).head_sha()
    stages = [migration.doctor(identity)["status"]]
    applied = migration.upgrade(identity, dry_run=False)
    stages.append(migration.doctor(identity)["status"])
    _check(
        applied["ok"] and files() != before and tree_git.TreeGitRepo(path).head_sha() != head,
        "upgrade",
    )
    result = migration.rollback(identity, applied["backup_id"])
    stages.append(migration.doctor(identity)["status"])
    _check(result["ok"] and result["verified_sha256"] and files() == before, "backup restore")
    _check(tree_git.TreeGitRepo(path).head_sha() == head, "rollback HEAD")
    _check(stages == ["upgrade_available", "current", "upgrade_available"], "schema states")
    return stages


def _skills(base):
    from harness.runtime.learning.learner import Learner, candidate
    from harness.runtime.learning.library import Revision

    def save(db, value):
        item = candidate(
            "skill",
            "sample",
            f"def sample(): return {value}",
            f"assert sample() == {value}",
            origin="hand",
        )
        db.admit(item, "proposed")
        row = Learner(db.directory).read("skill", "sample")
        _check(row["text"] == item.text and row["test"] == item.test, "skill readback")
        return row

    def snapshot(db):
        fresh = Learner(db.directory)
        return fresh.read("skill", "sample"), fresh.index(), fresh.version()

    owner, peer = [
        Learner(base / name / "library", {"learn": "on"}, create=True) for name in ("owner", "peer")
    ]
    save(peer, 9)
    other = snapshot(peer)
    first = save(owner, 1)
    second = save(owner, 2)
    _check(first["revision"] != second["revision"] and snapshot(peer) == other, "skill edit")
    key = "skills/sample.py"
    saved = Revision.read(owner.directory, first["revision"])
    owner.admit(
        candidate("skill", "sample", saved.source.decode(), saved.test.decode(), origin="hand"),
        "proposed",
    )
    restored, index, _ = snapshot(owner)
    history = [entry["revision"] for entry in index[key]["history"]]
    _check(history == [first["revision"], second["revision"], first["revision"]], "versions")
    _check(restored == first and snapshot(peer) == other, "skill rollback and peer")
    return {"revisions": history}


def _child():
    base = Path.cwd()
    if not (
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and base.name.startswith("native-history-")
        and all(
            Path(os.environ[k]).resolve().is_relative_to(base)
            for k in ("HOME", "USERPROFILE", "HARNESS_HOME", "HARNESS_DATA", "TEMP")
        )
        and os.environ.get("GIT_CONFIG_NOSYSTEM") == "1"
        and os.environ.get("GIT_CONFIG_GLOBAL") == os.devnull
        and os.environ.get("GIT_ALLOW_PROTOCOL") == "disabled"
    ):
        raise ValueError("isolated history lab required")
    with (
        patch.object(socket.socket, "connect", _deny),
        patch.object(socket.socket, "connect_ex", _deny),
        patch.object(socket.socket, "sendto", _deny),
        patch.object(socket, "getaddrinfo", _deny),
    ):
        from harness_agent.tree import migration, tree_git

        paths = tuple(base / name / "tree" for name in ("owner", "peer"))
        run = tree_git._run_git

        def local_git(path, *args, **kwargs):
            if args[0] == "--no-optional-locks" and args[1:] != ("status", "--porcelain"):
                raise ValueError("unexpected Git status arguments")
            if Path(path).resolve(strict=True) not in paths or args[0] not in {
                "init",
                "add",
                "commit",
                "--no-optional-locks",
                "log",
                "show",
                "revert",
                "tag",
                "rev-parse",
                "cat-file",
                "ls-tree",
                "reset",
                "update-index",
                "diff-files",
                "diff",
            }:
                raise ValueError("unexpected Git operation")
            kwargs["timeout"] = min(kwargs.get("timeout") or 4, 4)
            return run(path, *args, **kwargs)

        with (
            patch.object(tree_git, "_run_git", local_git),
            patch.object(migration, "_run_git", local_git),
        ):
            return {
                "tree": _tree_history(tree_git, paths),
                "skill": _skills(base),
                "peer_unchanged": True,
            }


def main():
    from ghostco import native

    home = os.environ.get("GHOSTCO_NATIVE_LAB_HOME")
    if not home or not Path(home).is_absolute():
        raise ValueError("absolute GHOSTCO_NATIVE_LAB_HOME required")
    root = native.checked(Path(home))
    git = shutil.which("git")
    if not git:
        raise RuntimeError("Git required")
    with tempfile.TemporaryDirectory(prefix="native-history-") as temp:
        base = Path(temp).resolve()
        env = native.environment(base)
        templates = base / "empty"
        templates.mkdir()
        env.update(
            PATH=str(Path(git).resolve().parent),
            GIT_ALLOW_PROTOCOL="disabled",
            GIT_CEILING_DIRECTORIES=str(base),
            GIT_TEMPLATE_DIR=str(templates),
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="core.hooksPath",
            GIT_CONFIG_VALUE_0=str(templates),
        )
        result = subprocess.run(
            native.command(root, "--child", script=Path(__file__)),
            check=False,
            cwd=base,
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        if result.returncode:
            raise RuntimeError(result.stderr[-1500:])
        print(json.dumps(json.loads(result.stdout)))


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        print(json.dumps(_child()))
    else:
        main()
