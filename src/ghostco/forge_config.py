"""Local repository references. Credentials are resolved by the client only."""

import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from ipaddress import IPv4Address
from pathlib import Path
from threading import Lock

from .config import _path

_INVALID = "リポジトリの設定を確認してください。"
_IO = "リポジトリの設定にアクセスできません。"
_LIMIT = 8
_WRITER = Lock()


def _origin(provider: str, url: str) -> bool:
    if provider == "github":
        return url == "https://github.com"
    if provider != "gitea":
        return False
    match = re.fullmatch(r"(https?)://([a-z0-9.-]{1,253})(?::([1-9][0-9]{0,4}))?", url)
    if not match:
        return False
    scheme, host, port = match.groups()
    if port and int(port) > 65535:
        return False
    if scheme == "http":
        return host == "127.0.0.1" and bool(port)
    labels = host.split(".")
    if re.fullmatch(r"[0-9]+|0x[0-9a-f]*", labels[-1]):
        try:
            return str(IPv4Address(host)) == host
        except ValueError:
            return False
    return (
        len(labels) > 1
        and labels[-1] != "localhost"
        and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)
    )


@dataclass(frozen=True, slots=True)
class Repository:
    alias: str
    provider: str
    base_url: str
    repo: str
    token_env: str = ""

    def __post_init__(self):
        if (
            not all(
                type(v) is str
                for v in (self.alias, self.provider, self.base_url, self.repo, self.token_env)
            )
            or not re.fullmatch(r"[a-z][a-z0-9-]{0,23}", self.alias)
            or not _origin(self.provider, self.base_url)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}", self.repo)
            or any(part in (".", "..") for part in self.repo.split("/"))
            or (self.token_env and not re.fullmatch(r"GHOSTCO_FORGE_[A-Z0-9_]+", self.token_env))
        ):
            raise ValueError(_INVALID)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError(_INVALID)
    return obj


def _regular(path: Path) -> Path:
    path = _path(path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return path
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(_INVALID)
    return path


def load(home: Path) -> dict[str, Repository]:
    try:
        path = _regular(home / "repositories.json")
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        data = json.loads(raw, object_pairs_hook=_unique)
        if (
            not isinstance(data, dict)
            or data.keys() != {"version", "repositories"}
            or type(data["version"]) is not int
            or data["version"] != 1
            or not isinstance(data["repositories"], dict)
            or len(data["repositories"]) > _LIMIT
        ):
            raise ValueError
        return {alias: Repository(alias, **row) for alias, row in data["repositories"].items()}
    except (TypeError, ValueError, RecursionError):
        raise ValueError(_INVALID) from None
    except OSError:
        raise OSError(_IO) from None


def optional(home: Path) -> dict[str, Repository]:
    # A broken optional registry must not disable the receiver or local stop commands.
    try:
        return load(home)
    except (ValueError, OSError):
        return {}


@contextmanager
def _editing(home: Path):
    try:
        _path(home).mkdir(mode=0o700, parents=True, exist_ok=True)
        with _WRITER, _regular(home / "repositories.lock").open("a+b") as lock:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            entries = load(home)
            yield entries
            rows = {}
            for alias, entry in entries.items():
                row = asdict(entry)
                del row["alias"]
                rows[alias] = row
            path = _regular(home / "repositories.json")
            with tempfile.TemporaryDirectory(dir=home) as folder:
                temp = Path(folder) / path.name
                with temp.open("x", encoding="utf-8") as stream:
                    json.dump({"version": 1, "repositories": rows}, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                temp.chmod(0o600)
                os.replace(temp, path)
    except OSError:
        raise OSError(_IO) from None


def add(home: Path, repository: Repository) -> None:
    if type(repository) is not Repository:
        raise ValueError(_INVALID)
    with _editing(home) as entries:
        if repository.alias in entries or len(entries) >= _LIMIT:
            raise ValueError("登録名の重複または登録上限を確認してください。")
        entries[repository.alias] = repository


def remove(home: Path, alias: str) -> None:
    with _editing(home) as entries:
        if type(alias) is not str or alias not in entries:
            raise ValueError("登録名が見つかりません。")
        del entries[alias]
