"""Offline transfer checks. Run in a dedicated single-process temporary home."""

import base64
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from unittest.mock import patch

from harness.paths import data, home
from harness_agent.identity import cards, take
from harness_agent.memory import state
from harness_agent.tree.reactions import Tree
from harness_agent.tree.tree_git import git_available


def check(ok, stage):
    if not ok:
        raise RuntimeError(stage)


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read(path):
    return path.read_text(encoding="utf-8")


def exercise() -> dict:
    base = Path(os.environ["HARNESS_HOME"]).resolve()
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        root = Path(tmp)
        empty = root / "empty"
        empty.mkdir()
        original = subprocess.Popen

        def guarded(args, *pos, **kwargs):
            check(
                args == [sys.executable, "-E", "-s", "check.py"]
                and Path(kwargs["cwd"]).resolve().is_relative_to(root),
                "unexpected process",
            )
            return original(args, *pos, **kwargs)

        with (
            # A first import under a patched shutil.which can otherwise trigger
            # a POSIX login-shell probe before our offline Git check.
            patch("harness.core.user_env.which", return_value=None),
            patch.object(shutil, "which", return_value=None),
            patch.object(subprocess, "Popen", guarded),
            patch.dict(
                os.environ,
                PATH=str(empty),
                HARNESS_HOME=tmp,
                HARNESS_DATA=tmp,
                HOME=tmp,
                USERPROFILE=tmp,
            ),
            patch.object(tempfile, "tempdir", tmp),
        ):
            check(home() == data() == root and not git_available(), "isolation")
            result = run(root)
            check(not any(root.rglob(".git")), "git write")
            return result


def migrate(root):
    old = state.agents_root() / "default"
    config = json.dumps({"schema": 1, "id": "default", "instructions": "legacy-style"})
    memory = json.dumps({"revision": 1, "entries": {"note": {"text": "old-note", "updated": 1}}})
    put(old / "identity.json", config)
    put(old / "memory.json", memory)
    put(
        root / "config.toml",
        '[personal]\nabout="legacy-owner"\ninstructions="extra-style"\n',
    )
    bot = state.Identity("default", create=False)
    check(
        read(old / "identity.v1.json") == config and read(old / "memory.json") == memory,
        "legacy originals",
    )
    check(
        "legacy-owner" in read(old / "USER.md")
        and all(t in read(old / "SOUL.md") for t in ("legacy-style", "extra-style")),
        "personal",
    )
    note = bot.memory()["entries"]["note"]
    check(note["text"] == "old-note" and note["scope"] == "private", "legacy memory")


def card_cases(root, bot):
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    bot.save_avatar_png(png)
    count = 0
    for version in (1, 2, 3):
        payload = {"name": "Sample", "description": "brief-style"}
        if version == 2:
            payload = {"spec": "chara_card_v2", "spec_version": "2.0", "data": payload}
        for ext in ("json", "png"):
            path = root / f"card{version}.{ext}"
            if version == 3:
                take.share_card(bot, path, confirm=lambda _: True)
            elif ext == "json":
                put(path, json.dumps(payload))
            else:
                raw = b"chara\0" + base64.b64encode(json.dumps(payload).encode())
                chunk = b"tEXt" + raw
                path.write_bytes(
                    png[:-12]
                    + len(raw).to_bytes(4, "big")
                    + chunk
                    + zlib.crc32(chunk).to_bytes(4, "big")
                    + png[-12:]
                )
            check(cards.read(path)["description"] == "brief-style", "card decode")
            target = state.Identity(f"card{count}", root=root / "cards")
            target.apply_card(path)
            check(
                target.name == "Sample"
                and "brief-style" in read(target.directory / "SOUL.md")
                and (target.directory / "avatar.png").exists() == (ext == "png"),
                "card apply",
            )
            count += 1
    return count


def external(root):
    for kind in ("openclaw", "hermes"):
        folder = root / kind
        skill = folder / "skills" / "sample"
        put(folder / "SOUL.md", "external-style")
        put(
            (folder if kind == "openclaw" else folder / "memories") / "MEMORY.md",
            "import-note",
        )
        put(skill / "SKILL.md", "Example")
        put(skill / ".env", "excluded")
        put(skill / "program.py", "pass")
        put(folder / "auth.json", "{}")
        report = take.import_from(kind, folder, id=kind, root=root / "imports")
        bot = state.Identity(kind, root=root / "imports", create=False)
        dest = bot.directory / "skills" / "sample"
        check(
            report["memory_entries"] == 1
            and "import-note" in str(bot.memory()["entries"])
            and "external-style" in read(bot.directory / "SOUL.md"),
            "import",
        )
        check(
            (dest / "SKILL.md").is_file()
            and (dest / "program.proposed.py").is_file()
            and not (dest / ".env").exists()
            and not (bot.directory / "auth.json").exists(),
            "import exclusions",
        )


def run(root):
    src = root / "source"
    bot = state.create("sample", root=src, display="Sample", soul="brief-style", user="owner-label")
    check(
        state.resolve(root=src) == bot.id and state.identities(src) == [bot.id],
        "single",
    )
    bot.rename("Renamed")
    check(state.Identity(bot.id, root=src, create=False).name == "Renamed", "rename")
    bot.rename("Sample")
    bot.remember("note", "private-note", source="main", expected=bot.memory()["revision"])
    check("owner-label" in read(bot.directory / "USER.md"), "owner")
    count = card_cases(root, bot)
    skill = bot.directory / "skills" / "increment"
    put(
        skill / "SKILL.md",
        "---\nname: increment\ndescription: add one\n---\nAdd one.\n",
    )
    put(skill / "program.py", "def increment(x):\n    return x+1\n")
    put(skill / "test.py", "assert increment(3)==4\n")
    put(bot.library / "reactive" / "sample.py", "pass")
    put(bot.library / "skills" / "sample.py", "pass")
    Tree(bot).add("local reminder", {"event": "qq.message"}, {"remind": "sample"}, about="local")
    for include in (False, True):
        clone = state.create(
            "copy" + str(include),
            source=bot.id,
            root=src,
            clone={"memory": True} if include else None,
        )
        check(
            bool(clone.memory()["entries"]) == include and clone.fingerprint != bot.fingerprint,
            "clone memory",
        )
        for name in (
            "SOUL.md",
            "USER.md",
            "avatar.png",
            "library/reactive/sample.py",
            "library/skills/sample.py",
        ):
            check(
                (clone.directory / name).read_bytes() == (bot.directory / name).read_bytes(),
                "clone files",
            )
        check(Tree(clone).node("local reminder") is None, "live reaction clone")
        state.use(clone.id, root=src)
        check(state.resolve(root=src) == clone.id, "selection")
        state.delete(clone.id, root=src)
        check(clone.id not in state.identities(src), "delete")
    transfer(root, bot)
    recover(root, bot)
    external(root)
    migrate(root)
    return {
        "card_imports": count,
        "clone_modes": 2,
        "package_adoptions": 2,
        "skill_tests": 1,
        "backup_restores": 1,
        "retire_cycles": 1,
        "legacy_migrations": 1,
        "external_imports": 2,
    }


def transfer(root, bot):
    token = secrets.token_hex(16)
    state.save(
        bot.directory / "places.json",
        [{"kind": "space", "id": "sample", "title": "Local", "token": token}],
    )
    soul = bot.directory / "SOUL.md"
    before = read(soul)
    put(soul, before + "\n" + token)
    try:
        take.collect(bot)
    except ValueError as error:
        check("credential" in str(error), "credential refusal")
    else:
        raise RuntimeError("secret accepted")
    put(soul, before)

    def quiet(_):
        pass

    dest = str(root / "out")
    check(
        take.share(bot, dest, confirm=lambda _: False, log=quiet)["needs_consent"]
        and not Path(dest).exists(),
        "consent",
    )
    for include in (False, True):
        sent = take.share(bot, dest, with_memory=include, confirm=lambda _: True, log=quiet)
        target = root / ("adopt" + str(include))
        report = take.adopt(sent["sent"], root=target, id="received", log=quiet)
        new = state.Identity("received", root=target, create=False)
        check(
            new.fingerprint != bot.fingerprint
            and ("private-note" in str(new.memory()["entries"])) == include,
            "adoption",
        )
        check(
            not report["skipped"] and Tree(new).node("local reminder")["enabled"] is False,
            "disabled",
        )
        check(
            "brief-style" in read(new.directory / "SOUL.md")
            and (new.directory / "avatar.png").read_bytes()
            == (bot.directory / "avatar.png").read_bytes(),
            "adopted persona",
        )
        skill = new.directory / "skills" / "increment"
        check(
            (skill / "program.proposed.py").exists() and not (skill / "program.py").exists(),
            "proposed",
        )
        if not include:
            tests = take.test_adopted(new, names=["increment"])
            check(
                len(tests) == 1 and tests[0]["ok"] and (skill / "program.py").exists(),
                "own test",
            )


def recover(root, bot):
    path = root / "local.harness-backup"
    phrase = secrets.token_urlsafe(24)
    take.backup(bot, path, phrase)
    dest = root / "restore"
    take.restore(path, phrase, root=dest)
    restored = state.Identity(bot.id, root=dest, create=False)
    check(
        restored.fingerprint == bot.fingerprint
        and bool(bot.fingerprint)
        and restored.memory()["entries"]["note"]["text"] == "private-note",
        "restore",
    )
    for name in ("SOUL.md", "USER.md", "avatar.png", "places.json"):
        check(
            (restored.directory / name).read_bytes() == (bot.directory / name).read_bytes(),
            "restored files",
        )
    key = Path(".keys") / (bot.id + ".json")
    check(state.read(bot.root / key, {}) == state.read(dest / key, None), "restored key")
    take.retire(bot, notify_host=False)
    try:
        state.resolve(bot.id, root=bot.root)
    except state.IdentityError:
        pass
    else:
        raise RuntimeError("retired resolution")
    take.unretire(bot, notify_host=False)
    check(state.resolve(bot.id, root=bot.root) == bot.id, "reactivation")
