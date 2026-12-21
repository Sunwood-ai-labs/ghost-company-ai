"""Read operator-managed public page registrations without resolving hosts."""

import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

_LIMIT = 32 * 1024
_RESERVED = {"work", "public", "personal", "all", "here", "channel"}
_PRIVATE = {
    "alt",
    "arpa",
    "corp",
    "example",
    "home",
    "internal",
    "intranet",
    "invalid",
    "lan",
    "local",
    "localdomain",
    "localhost",
    "onion",
    "private",
    "test",
}
_EXAMPLES = {"example.com", "example.net", "example.org"}
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
# Accept a conservative subset of canonical pages. No percent escapes, Unicode,
# or delimiters subject to browser normalization.
_PAGE = re.compile(r"https://([a-z0-9.-]+)(/[A-Za-z0-9._~/-]*)")


@dataclass(frozen=True)
class Source:
    alias: str
    start: str
    links: tuple[str, ...]
    revision: str


def _require(ok: bool) -> None:
    if not ok:
        raise ValueError


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    _require(len(result) == len(pairs))
    return result


def _host(url: str) -> str:
    match = _PAGE.fullmatch(url)
    if not match:
        raise ValueError
    host, path = match.groups()
    labels = host.split(".")
    _require(len(host) <= 253 and len(labels) >= 2)
    _require(all(_LABEL.fullmatch(part) and not part.startswith("xn--") for part in labels))
    _require(re.fullmatch("[a-z]{2,63}", labels[-1]) is not None)
    _require(labels[-1] not in _PRIVATE and ".".join(labels[-2:]) not in _EXAMPLES)
    _require("//" not in path and not {".", ".."}.intersection(path.split("/")))
    return host


def _read(home: Path) -> bytes:
    directory = home / "browser"
    path = directory / "sources.json"
    for item in (home, directory, path):
        info = item.lstat()
        _require(not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        if item == path:
            _require(stat.S_ISREG(info.st_mode) and info.st_size <= _LIMIT)
        else:
            _require(stat.S_ISDIR(info.st_mode))
    with path.open("rb") as stream:
        _require(os.path.samestat(info, os.fstat(stream.fileno())))
        raw = stream.read(_LIMIT + 1)
    _require(len(raw) == info.st_size)
    return raw


def catalog(home: Path) -> dict[str, Source]:
    """Load exactly the same registration file for the operator and the reader."""
    try:
        try:
            (home / "browser" / "sources.json").lstat()
        except FileNotFoundError:
            return {}
        raw = _read(home)
        entries = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        _require(isinstance(entries, dict) and len(entries) <= 20)
        for name, entry in entries.items():
            _require(re.fullmatch("[a-z][a-z0-9-]{0,23}", name) is not None)
            _require(name not in _RESERVED)
            _require(isinstance(entry, dict) and entry.keys() <= {"start", "links"})
            host = _host(entry["start"])
            links = entry.get("links", [])
            _require(isinstance(links, list) and len(links) <= 12)
            _require(all(_host(link) == host for link in links))
            _require(len(set(links)) == len(links))
        revision = hashlib.sha256(raw).hexdigest()
        return {
            name: Source(name, entry["start"], tuple(entry.get("links", [])), revision)
            for name, entry in entries.items()
        }
    except (OSError, KeyError, ValueError, TypeError, RecursionError):
        raise ValueError("Invalid browser source.") from None


def load(home: Path, alias: str) -> Source:
    try:
        return catalog(home)[alias]
    except (TypeError, KeyError):
        raise ValueError("Invalid browser source.") from None
