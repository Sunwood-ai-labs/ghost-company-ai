"""Offline clone child for the pinned Harness SDK. Never execute imported programs."""

import os
import shutil
import stat
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path


def _check(path, *, recursive=False):
    info = path.lstat()
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError
    if stat.S_ISDIR(info.st_mode):
        if recursive:
            for child in path.iterdir():
                _check(child, recursive=True)
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError


def _publish(folder, dest):
    # POSIX rename alone can replace an existing empty directory.
    if os.name == "nt":
        folder.rename(dest)
    elif sys.platform == "linux":
        import ctypes

        rename = ctypes.CDLL(None, use_errno=True).renameat2
        if rename(-100, os.fsencode(folder), -100, os.fsencode(dest), 1):
            raise OSError(ctypes.get_errno())
    else:
        raise ValueError


def _prepare(root, stage, source, target):
    from harness_agent.identity import take
    from harness_agent.memory import state
    from harness_agent.tree import share
    from harness_agent.tree.reactions import Tree

    # Tree construction may migrate nodes. Only open a disposable snapshot with the SDK.
    origin = root / source
    snapshot = stage / source
    snapshot.mkdir()
    if state.read(origin / "identity.json", {}).get("format") != state.FORMAT:
        raise ValueError
    if (origin / ".upgrade-pending.json").exists() or (
        (origin / "tree").exists() and not (origin / "tree/manifest.json").is_file()
    ):
        raise ValueError
    for name in (
        "identity.json",
        "SOUL.md",
        "USER.md",
        "IDENTITY.md",
        "avatar.png",
        "tree",
        "reactions.json",
        "skills",
        "library",
        "places.json",
        "channels",
    ):
        path = origin / name
        if path.is_dir():
            shutil.copytree(
                path, snapshot / name, ignore=shutil.ignore_patterns(".git", "__pycache__")
            )
        elif path.is_file():
            shutil.copyfile(path, snapshot / name)
    src = state.Identity(source, root=stage, create=False)
    # Consult the real key for SDK credential detection without copying the key.
    src.root = root
    collected = take.collect(src)
    files = collected["files"]
    bundle = share.export_subtree(src, include_skills=False)
    if set(collected["reactions"]) != {node["name"] for node in bundle["nodes"]}:
        raise ValueError
    dst = state.create(
        target,
        root=stage,
        display=src.name,
        avatar_preset=src.config.get("avatar_preset"),
        avatar_bytes=files.get("avatar.png"),
    )
    secrets = [value.encode() for value in take._secrets(src)]
    for name in ("SOUL.md", "USER.md", "IDENTITY.md"):
        if (snapshot / name).is_file():
            raw = (snapshot / name).read_bytes()
            if any(secret in raw for secret in secrets):
                raise ValueError
            (dst.directory / name).write_bytes(raw)
    for name in files:
        if not name.startswith("skills/"):
            continue
        if (
            Path(name).name not in {"SKILL.md", "program.py", "test.py"}
            or len(Path(name).parts) != 3
        ):
            raise ValueError
        # collect also synthesizes SKILL.md folders from the learning library.
        # Avoid duplicating those programs or overwriting a same-named local skill.
        original = snapshot / name
        if not original.is_file():
            continue
        raw = original.read_bytes()
        if any(secret in raw for secret in secrets):
            raise ValueError
        path = dst.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    # Keep the library layout too, without carrying over its performance index.
    for category in ("skills", "tests", "reactive"):
        for path in (src.library / category).glob("*.py"):
            if category == "skills" and path.stem not in collected["skills"]:
                raise ValueError
            raw = path.read_bytes()
            if any(secret in raw for secret in secrets):
                raise ValueError
            folder = dst.library / category
            folder.mkdir(exist_ok=True)
            (folder / path.name).write_bytes(raw)
    if bundle["nodes"]:
        share.apply_import(dst, source_identity=src, include_skills=False, enable_imported=False)
        tree = Tree(dst)
        for node in bundle["nodes"]:
            if tree.node(node["name"])["enabled"] is not False:
                raise ValueError
    if dst.fingerprint == src.fingerprint or dst.memory()["entries"]:
        raise ValueError
    return len(bundle["nodes"])


def _offline(event, args):
    if event.startswith(
        ("socket.", "subprocess.", "os.exec", "os.spawn", "os.startfile", "os.system")
    ):
        raise FileNotFoundError("offline identity copy")


def clone(source, target):
    from harness.host import _start_lock, address_file
    from harness_agent.memory import state
    from harness_agent.tree import tree_git

    here = Path.cwd()
    root = here / "packages/agents"
    host = here / "harness/host"
    if not (
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and here == Path(os.environ["HOME"])
        and root == state.agents_root()
        and address_file() == host / "host.json"
    ):
        raise ValueError
    tree_git._GIT_BIN = None
    for name in (source, target):
        if Path(state.identifier(name)).is_reserved():
            raise ValueError
    for path in (here / "packages", here / "harness", root, root / ".keys"):
        _check(path)
    for path in (host, host / "start.lock", here / "harness/config.toml"):
        if os.path.lexists(path):
            _check(path)
    dest = root / target
    key = root / ".keys" / (target + ".json")
    with _start_lock(seconds=1):
        if os.path.lexists(address_file()):
            raise RuntimeError
        if os.path.lexists(dest) or os.path.lexists(key):
            raise FileExistsError
        _check(root / source, recursive=True)
        _check(root / ".keys" / (source + ".json"))
        with tempfile.TemporaryDirectory(dir=root, prefix=".clone-") as tmp:
            stage = Path(tmp)
            count = _prepare(root, stage, source, target)
            if os.path.lexists(address_file()):
                raise RuntimeError
            staged_key = stage / ".keys" / key.name
            os.link(staged_key, key)
            try:
                _publish(stage / target, dest)
            except BaseException:
                if staged_key.samefile(key):
                    key.unlink()
                raise
            return count


if __name__ == "__main__":
    sys.addaudithook(_offline)
    try:
        with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
            count = clone(*sys.argv[1:])
    except Exception:  # noqa: BLE001 - SDK errors can include credentials and entire nodes.
        print(
            "複製できません。ホストを停止し、複製元の形式・リンク・秘密情報と宛先の重複を確認してください。",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    print(f"新しい個体を作成しました。追加の反応 {count} 件は無効です。")
