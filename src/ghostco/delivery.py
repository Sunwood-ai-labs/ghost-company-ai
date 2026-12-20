"""Prepare an adopted TeamCase patch in a separate local Git worktree."""

import base64
import io
import os
import re
import sqlite3
import subprocess
import uuid
from contextlib import closing
from pathlib import Path

from .ledger import _digest
from .review import _chain, _check, _locate, _match_ledger, _render
from .team import _MAX, _SECRET, _encoded, _identifier, _safe_name


def _adopted(home: Path, repo: Path, job: str, patch: str) -> tuple[dict, dict]:
    _identifier(job)
    _check(isinstance(patch, str) and re.fullmatch("P[0-9a-f]{63}", patch))
    records = _chain(_locate(home, patch), job, patch)
    _match_ledger(home, job, records)
    _render(records)
    step = len(records) - 1
    qa, result = records[step]
    _check(step in (3, 5) and result["payload"]["passed"] is True and result["payload"]["checks"])
    uri = (home / "data/ledger.sqlite3").as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as db:
            row = db.execute(
                """SELECT workspace, state, step, patch_ref, qa_ref, choice
                   FROM jobs JOIN patch_decisions USING(job_id) WHERE job_id=?""",
                (job,),
            ).fetchone()
    except sqlite3.Error as exc:
        raise ValueError("本人の !adopt 記録を確認できません。") from exc
    if row != (_digest(os.path.normcase(str(repo))), "DONE", step, patch, qa, "adopt"):
        raise ValueError("作業先または本人の !adopt 記録が一致しません。")
    return records[0][1]["payload"], records[step - 1][1]["payload"]


def _git(repo: Path, *args: str, data: bytes = b"") -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_ALLOW_PROTOCOL="",
        GIT_NO_LAZY_FETCH="1",
        GIT_OPTIONAL_LOCKS="0",
        GIT_TERMINAL_PROMPT="0",
    )
    return subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "-c",
            "core.hooksPath=" + os.devnull,
            "-c",
            "core.fsmonitor=false",
            "-c",
            "submodule.recurse=false",
            "-c",
            "gc.auto=0",
            *args,
        ],
        cwd=repo,
        env=env,
        input=data,
        capture_output=True,
        check=True,
        timeout=10,
    ).stdout


def _baseline(repo: Path, head: str, base: dict, changes: dict) -> None:
    # Same projection as team._head, using only the restricted Git environment.
    blobs = {}
    total = 0
    tracked = set()
    for entry in _git(repo, "ls-tree", "-rlz", head).split(b"\0"):
        if not entry:
            continue
        info, raw = entry.split(b"\t", 1)
        mode, kind, oid, length = info.split()
        name = raw.decode()
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise ValueError("リンク・サブモジュールを含む作業先には適用できません。")
        if name.casefold() in tracked:
            raise ValueError("大文字・小文字だけが異なるパスが競合します。")
        tracked.add(name.casefold())
        if _safe_name(name):
            total += int(length)
            _check(total <= _MAX and len(blobs) < 4096)
            blobs[name] = oid, length
    batch = io.BytesIO(
        _git(repo, "cat-file", "--batch", data=b"".join(oid + b"\n" for oid, _ in blobs.values()))
    )
    files = {}
    for name, (oid, length) in blobs.items():
        _check(batch.readline().split() == [oid, b"blob", length])
        content = batch.read(int(length))
        _check(batch.read(1) == b"\n")
        if not _SECRET.search(content):
            files[name] = content
    if _encoded(files) != base:
        raise ValueError("基準版と現在の HEAD の内容が異なります。")
    folders = {p.as_posix() for n in tracked for p in Path(n).parents}
    for name in changes:
        key = name.casefold()
        if (
            (name not in base and key in tracked)
            or key in folders
            or any(p.as_posix() in tracked for p in Path(key).parents)
        ):
            raise ValueError("追加先が既存のパスと競合します。")
        tracked.add(key)
        folders.update(p.as_posix() for p in Path(key).parents)
        if name not in base and os.path.lexists(repo / name):
            raise ValueError("追加先が元の作業ツリーのファイルと競合します。")


def _ordinary_index(repo: Path) -> bool:
    """Git status alone can skip trusted or sparse index entries."""
    return all(
        not entry or entry[:1] == b"H" for entry in _git(repo, "ls-files", "-v", "-z").split(b"\0")
    )


def _preflight(repo: Path, base: dict, changes: dict) -> str:
    keys = _git(repo, "config", "--name-only", "--list", "-z").lower().split(b"\0")
    if any(
        k.startswith(
            (
                b"filter.",
                b"include.",
                b"includeif.",
                b"core.worktree",
                b"core.sparsecheckout",
                b"extensions.partialclone",
                b"core.alternaterefscommand",
            )
        )
        or k.endswith(b".promisor")
        for k in keys
    ):
        raise ValueError("外部フィルターなどの Git 設定を確認してください。")
    _check(not _git(repo, "rev-parse", "--show-prefix").strip())
    head = _git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if _git(repo, "ls-files", "-u", "-z"):
        raise ValueError("元の作業ツリーに未解決の競合があります。")
    if _git(
        repo, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=all"
    ) or not _ordinary_index(repo):
        raise ValueError("元の作業ツリーに未確定の変更または検査対象外のファイルがあります。")
    if head != base.get("commit"):
        raise ValueError("基準版に記録したコミットと現在の HEAD が一致しません。")
    _baseline(repo, head, base["files"], changes)
    return head


def prepare(
    home: Path, workspace: Path, job_id: str, patch_ref: str, destination: Path | None = None
) -> str:
    """Check only by default. Raise ValueError on any failed prerequisite."""
    try:
        home, repo = home.resolve(), workspace.resolve(strict=True)
        base, patch = _adopted(home, repo, job_id, patch_ref)
        changes = {n: base64.b64decode(v, validate=True) for n, v in patch["changed"].items()}
        deleted = patch["deleted"]
        if any(re.search(r"(?i)(?:^|/)git~[0-9]+(?:/|$)", n) for n in [*changes, *deleted]):
            raise ValueError("Git 管理領域の別名になる可能性があります。")
        head = _preflight(repo, base, changes)
        summary = (
            f"提出版 {patch_ref}　HEAD {head}　追加・更新 {len(changes)}件　削除 {len(deleted)}件"
        )
        if destination is None:
            return "適用前確認 OK（未適用）　" + summary
        dest = destination.parent.resolve(strict=True) / destination.name
        if (
            not destination.name
            or os.path.lexists(dest)
            or dest.is_relative_to(repo)
            or dest.is_relative_to(home / "cases")
            or dest.is_relative_to(home / "data")
        ):
            raise ValueError("適用先には元の作業ツリー外の未作成ディレクトリを指定してください。")
        branch = "ghostco/" + patch_ref[:13] + "-" + uuid.uuid4().hex[:12]
        dest.mkdir(mode=0o700)
        _git(repo, "worktree", "add", "-b", branch, "--", str(dest), head)
        for name in deleted:
            (dest / name).unlink()
        for name, content in changes.items():
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("wb" if name in base["files"] else "xb") as stream:
                stream.write(content)
        _check(all((dest / n).read_bytes() == data for n, data in changes.items()))
        _check(all(not (dest / n).exists() for n in deleted))
        _check(_git(dest, "rev-parse", "HEAD").decode().strip() == head)
        _check(_git(dest, "branch", "--show-current").decode().strip() == branch)
        return f"別作業ツリーに適用（未コミット） {dest}　ブランチ {branch}\n{summary}"
    except (
        OSError,
        subprocess.SubprocessError,
        sqlite3.Error,
        KeyError,
        TypeError,
        RecursionError,
        UnicodeError,
    ) as exc:
        raise ValueError(
            "提出記録または Git 操作を確認できません。適用先の状態を確認してください。"
        ) from exc
