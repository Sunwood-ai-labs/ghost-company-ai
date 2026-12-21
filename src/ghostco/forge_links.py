"""One immutable forge binding per verified Mattermost thread."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .config import _path
from .forge_config import Repository
from .ledger import Scope


@dataclass(frozen=True)
class Link:
    alias: str
    identity: str
    issue: int | None
    pr: int | None
    head: str
    repo_id: int

    def __post_init__(self) -> None:
        if not isinstance(self.alias, str) or not re.fullmatch("[a-z][a-z0-9-]{0,23}", self.alias):
            raise ValueError("invalid forge alias")
        if not isinstance(self.identity, str) or not re.fullmatch("[0-9a-f]{64}", self.identity):
            raise ValueError("invalid forge identity")
        if type(self.repo_id) is not int or not 0 < self.repo_id < 2**63:
            raise ValueError("invalid repository id")
        for number in (self.issue, self.pr):
            if number is not None and (type(number) is not int or not 1 <= number <= 2147483647):
                raise ValueError("invalid issue or PR number")
        if self.issue == self.pr:
            raise ValueError("expected an issue, a PR, or two distinct numbers")
        pattern = "" if self.pr is None else "[0-9a-f]{40}"
        if not isinstance(self.head, str) or not re.fullmatch(pattern, self.head):
            raise ValueError("invalid PR head")


@dataclass(frozen=True)
class Reference:
    """Only these seven values cross the boundary into Mattermost."""

    repo: Repository
    link: Link
    head: str

    def __post_init__(self):
        if self.repo.alias != self.link.alias or not re.fullmatch(
            "[0-9a-f]{40}" if self.link.pr else "", self.head
        ):
            raise ValueError("invalid reference")

    def payload(self):
        return json.dumps(
            {
                "provider": self.repo.provider,
                "base": self.repo.base_url,
                "repo": self.repo.repo,
                "issue": self.link.issue,
                "pr": self.link.pr,
                "head": self.head,
                "original": self.link.head,
            },
            separators=(",", ":"),
        )


def _key(scope: Scope) -> bytes:
    if not isinstance(scope, Scope):
        raise ValueError("invalid scope")  # noqa: TRY004 - callers handle ValueError
    parts = (scope.site, scope.owner, scope.channel, scope.root)
    if not all(isinstance(part, str) and part.strip() for part in parts):
        raise ValueError("incomplete scope")
    return hashlib.sha256(json.dumps(parts).encode()).digest()


def _values(scope: Scope, link: Link) -> tuple:
    if not isinstance(link, Link):
        raise ValueError("invalid forge link")  # noqa: TRY004 - callers handle ValueError
    return _key(scope), link.alias, link.identity, link.issue, link.pr, link.head, link.repo_id


# Standalone databases directly under data/ are reserved for legacy receipt import.
_PATH = Path("data/forge/links.sqlite3")


def _database(home: Path):
    path = _path(home / _PATH)
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("invalid binding database")
    return path


def read(home: Path, scope: Scope) -> Link | None:
    key = _key(scope)
    path = _database(home)
    if not path.exists():
        return None
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='links'").fetchone():
            return None
        row = db.execute(
            "SELECT alias, identity, issue, pr, head, repo_id FROM links WHERE thread=?", (key,)
        ).fetchone()
        return Link(*row) if row else None


def bind(home: Path, scope: Scope, link: Link) -> None:
    values = _values(scope, link)
    path = _database(home)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("""CREATE TABLE IF NOT EXISTS links (
            thread BLOB PRIMARY KEY NOT NULL, alias TEXT NOT NULL, identity TEXT NOT NULL,
            issue INTEGER, pr INTEGER, head TEXT NOT NULL, repo_id INTEGER NOT NULL
        )""")
        result = db.execute(
            "INSERT INTO links VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(thread) DO NOTHING", values
        )
        if result.rowcount != 1:
            raise ValueError("thread already bound")


def unbind(home: Path, scope: Scope, expected: Link) -> None:
    values = _values(scope, expected)
    path = _database(home)
    if not path.exists():
        raise ValueError("thread not bound")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        result = db.execute(
            "DELETE FROM links WHERE thread=? AND alias=? AND identity=? "
            "AND issue IS ? AND pr IS ? AND head=? AND repo_id=?",
            values,
        )
        if result.rowcount != 1:
            raise ValueError("binding missing or changed")
