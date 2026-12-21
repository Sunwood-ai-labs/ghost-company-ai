"""Configuration shared by both entry points and offline state transfer."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import sys
import tempfile
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from getpass import getpass
from pathlib import Path
from urllib.parse import urlsplit


def _option(name: str, default: str = "") -> str:
    keys = ["GHOSTCO_" + name, "NEKOSHIFT_" + name]
    if name.startswith("MM_"):
        keys.append(name)
    values = {os.environ[k] for k in keys if k in os.environ}
    if len(values) > 1:
        raise ValueError("新旧の設定が競合しています。")
    return next(iter(values), default)


def _path(path: Path) -> Path:
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("絶対パスを指定してください。")
    for part in (*reversed(path.parents), path):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise ValueError("リンクを含む保存先は使用できません。")
    return path.resolve()


def _directory(path: Path) -> Path:
    path = _path(path)
    if (
        path == path.parent
        or path == Path.home().resolve()
        or (path.exists() and not path.is_dir())
    ):
        raise ValueError("専用ディレクトリを指定してください。")
    return path


def _private(path: Path) -> None:
    if os.name != "nt" and path.exists():
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("保存先へのアクセスを所有者だけに限定してください。")


def home_dir(*, create: bool = True) -> Path:
    explicit = _option("HOME")
    if explicit:
        home = _directory(Path(explicit))
    else:
        new, old = (_directory(Path.home() / name) for name in (".ghostco", ".nekoshift"))
        used = [p for p in (new, old) if p.exists() and any(p.iterdir())]
        if len(used) > 1:
            raise ValueError("新旧の保存先にデータがあります。使用する保存先を明示してください。")
        home = used[0] if used else new
    _private(home)
    if create:
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ("data", "browser", "data/model.json", "data/ledger.sqlite3"):
        _path(home / name)
    return home


def _site(value: str) -> str:
    try:
        url = urlsplit(value)
        host = url.hostname or ""
        port = url.port
    except ValueError:
        raise ValueError("サイトの URL が不正です。") from None
    loopback = host in {"localhost", "127.0.0.1", "::1"}
    if (
        not host
        or url.username is not None
        or url.query
        or url.fragment
        or re.search(r"[\s\\%?#\x00-\x1f]", value)
        or url.path.rstrip("/").lower().endswith("/api/v4")
        or ".." in url.path.split("/")
        or not (url.scheme == "https" or (url.scheme == "http" and loopback))
    ):
        raise ValueError("サイトの URL を確認してください。")
    authority = f"[{host}]" if ":" in host else host
    if port is not None and port != (443 if url.scheme == "https" else 80):
        authority += f":{port}"
    return f"{url.scheme}://{authority}{url.path.rstrip('/')}"


@dataclass(frozen=True)
class Settings:
    home: Path
    workspace: Path
    site: str
    owner: str
    token: str = field(repr=False)

    @property
    def ledger(self) -> Path:
        return self.home / "data" / "ledger.sqlite3"

    @classmethod
    def environment(cls) -> Settings:
        home = home_dir()
        workspace = _directory(Path(_option("WORKSPACE")))
        protected = [
            home,
            *(Path.home() / name for name in (".ghostco", ".nekoshift", ".ghostco-locks")),
        ]
        if not workspace.is_dir() or any(
            workspace.is_relative_to(path) or path.is_relative_to(workspace) for path in protected
        ):
            raise ValueError("保存先と重ならない既存の作業ディレクトリを指定してください。")
        site = _site(_option("MM_URL"))
        owner = _option("MM_OWNER_ID")
        token = _option("MM_BOT_TOKEN")
        if not re.fullmatch("[a-z0-9]{26}", owner):
            raise ValueError("本人 ID が不正です。")
        if not token and sys.stdin.isatty():
            token = getpass("Bot トークン: ")
        if not token or any(c.isspace() or not c.isprintable() for c in token):
            raise ValueError("Bot トークンを確認してください。")
        return cls(home, workspace, site, owner, token)


@contextmanager
def _locks(*paths: Path) -> Iterator[None]:
    root = _path(Path.home() / ".ghostco-locks")
    root.mkdir(mode=0o700, exist_ok=True)
    _private(root)
    with ExitStack() as stack:
        for path in sorted(set(paths)):
            key = hashlib.sha256(os.fsencode(os.path.normcase(path))).hexdigest()
            handle = stack.enter_context(_path(root / key).open("a+b"))
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise RuntimeError("同じ保存先または作業先を別のプロセスが使用中です。") from None
        yield


@contextmanager
def instance_lock(home: Path, workspace: Path) -> Iterator[None]:
    with _locks(_directory(home), _directory(workspace)):
        yield


def legacy_ids(home: Path, site: str, owner: str) -> set[str]:
    site = _site(site)
    data = home / "data"
    if (
        data.is_dir()
        and not (data / "received.json").exists()
        and any(
            db.suffix.lower() in {".db", ".sqlite", ".sqlite3"} and db.name != "ledger.sqlite3"
            for db in data.iterdir()
        )
    ):
        raise ValueError("旧台帳の可能性があります。受信記録を移行してから起動してください。")
    return {post for origin, user, post in _records(home) if origin == site and user == owner}


def _records(home: Path) -> set[tuple[str, str, str]]:
    path = _path(home / "data" / "received.json")
    if not path.exists():
        return set()
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            raise TypeError
        ids = set()
        for row in rows:
            if (
                not isinstance(row, dict)
                or set(row) != {"site", "owner", "post_id"}
                or not all(isinstance(v, str) for v in row.values())
                or not re.fullmatch("[a-z0-9]{26}", row["owner"])
                or not re.fullmatch("[a-z0-9]{26}", row["post_id"])
            ):
                raise ValueError
            ids.add((_site(row["site"]), row["owner"], row["post_id"]))
        return ids
    except (TypeError, ValueError, OSError):
        raise ValueError("旧受信記録を確認してください。") from None


def _manifest(root: Path) -> dict[Path, bytes | None]:
    result = {}
    for folder, dirs, files in os.walk(root, onerror=_raise_io):
        for name in dirs + files:
            entry = _path(Path(folder) / name)
            key = entry.relative_to(root)
            if entry.is_dir():
                result[key] = None
            elif entry.is_file() and entry.stat().st_nlink == 1:
                with entry.open("rb") as stream:
                    result[key] = hashlib.file_digest(stream, "sha256").digest()
            else:
                raise ValueError("特殊ファイルを移行できません。")
    return result


def _raise_io(error: OSError) -> None:
    raise error


def _copy_verified(source: Path, target: Path, *, archive: bool) -> None:
    manifest = _manifest(source)
    if not archive:
        manifest = {
            key: digest
            for key, digest in manifest.items()
            if key.parts[0] == "browser"
            or key.as_posix()
            in {"data", "data/model.json", "data/received.json", "data/profiles.json"}
        }
    if not any(v is not None for v in manifest.values()):
        raise ValueError("移行可能なデータがありません。")
    for key, digest in manifest.items():
        dest = target / key
        if digest is None:
            dest.mkdir(mode=0o700)
        else:
            shutil.copyfile(source / key, dest)
            dest.chmod(0o600)
    if _manifest(target) != manifest:
        raise ValueError("コピーの照合に失敗しました。")


def _transfer(source: Path, target: Path, *, backup: bool) -> Path:
    source, target = _directory(source), _directory(target)
    if (
        not source.is_dir()
        or target.is_relative_to(source)
        or source.is_relative_to(target)
        or not target.parent.is_dir()
    ):
        raise ValueError("移行元と移行先を確認してください。")
    _private(source)
    _private(target)
    with _locks(source, target):
        if target.exists() and any(target.iterdir()):
            raise ValueError("既存データは統合できません。")
        if (source / "data" / "ledger.sqlite3").exists():
            raise ValueError("稼働済みの新台帳は移行できません。")
        if not (source / "data/received.json").is_file():
            raise ValueError("移行には受信記録のエクスポートが必要です。")
        _records(source)
        snapshot = source
        if backup:
            with tempfile.TemporaryDirectory(
                prefix=".ghostco-partial-", dir=target.parent
            ) as scratch:
                partial = Path(scratch)
                _copy_verified(source, partial, archive=True)
                snapshot = target.parent / (".ghostco-backup-" + secrets.token_hex(12))
                partial.rename(snapshot)
        staging = Path(tempfile.mkdtemp(prefix=".ghostco-stage-", dir=target.parent))
        try:
            _copy_verified(snapshot, staging, archive=False)
            for policy in (staging / "browser").glob("*.json"):
                try:
                    data = json.loads(policy.read_text(encoding="utf-8"))
                except ValueError:
                    raise ValueError("プロファイル設定を確認してください。") from None
                if isinstance(data, dict) and "share" in data:
                    data.update(share=False, revision=secrets.token_hex(16))
                    policy.write_text(json.dumps(data), encoding="utf-8")
            if target.exists():
                target.rmdir()
            staging.rename(target)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        return snapshot


def migrate(source: Path, target: Path) -> Path:
    """Return the private backup directory after a verified offline copy."""
    return _transfer(source, target, backup=True)


def restore(source: Path, target: Path) -> Path:
    """Restore supported state from a backup to an unused directory."""
    _transfer(source, target, backup=False)
    return target
