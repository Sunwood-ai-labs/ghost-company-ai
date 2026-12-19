"""Extract a minimal receipt list from an offline SQLite snapshot."""

import json
import os
import re
import sqlite3
import stat
from contextlib import closing
from pathlib import Path

from .config import _path, _site


def _read(source: Path, table: str, columns: tuple[str, ...]) -> set[tuple[str, str, str]]:
    info = source.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError
    for suffix in ("-wal", "-shm", "-journal"):
        try:
            source.with_name(source.name + suffix).lstat()
        except FileNotFoundError:
            continue
        raise ValueError

    records = set()
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        if table.lower().startswith("sqlite_") or not any(
            row[1:3] == (table, "table") for row in db.execute("PRAGMA main.table_list")
        ):
            raise ValueError
        actual = {
            row[1] for row in db.execute(f'PRAGMA main.table_xinfo("{table}")') if row[6] == 0
        }
        if not actual.issuperset(columns):
            raise ValueError
        projection = ", ".join(f'"{column}"' for column in columns)
        for site, owner, post in db.execute(f'SELECT {projection} FROM main."{table}"'):
            if not isinstance(site, str) or not all(
                isinstance(value, str) and re.fullmatch("[a-z0-9]{26}", value)
                for value in (owner, post)
            ):
                raise ValueError
            records.add((_site(site), owner, post))
    return records


def export_receipts(
    source: Path,
    target: Path,
    *,
    table: str,
    site: str = "site",
    owner: str = "owner",
    post: str = "post_id",
) -> int:
    """Create a new received.json and return its distinct receipt count."""
    try:
        columns = (site, owner, post)
        if (
            not all(
                isinstance(name, str) and re.fullmatch("[A-Za-z0-9_]+", name)
                for name in (table, *columns)
            )
            or len(set(columns)) != 3
        ):
            raise ValueError
        if os.name == "nt" and any(
            path.is_reserved() or any(":" in part for part in path.parts[1:])
            for path in (source, target)
        ):
            raise ValueError
        source, target = _path(source), _path(target)
        if any(target == Path(str(source) + suffix) for suffix in ("-wal", "-shm", "-journal")):
            raise ValueError
        records = _read(source, table, columns)
        data = [
            {"site": origin, "owner": user, "post_id": post_id}
            for origin, user, post_id in sorted(records)
        ]
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8") + b"\n"
        fd = os.open(
            target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600
        )
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
        except OSError:
            target.unlink()
            raise
        return len(records)
    except (OSError, ValueError, sqlite3.Error, OverflowError, RuntimeError):
        raise ValueError("受信記録の変換に失敗しました。入力と出力先を確認してください。") from None
