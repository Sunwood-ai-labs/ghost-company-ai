"""Private records for a caller-verified owner DM. No voting credentials are added."""

import re
from dataclasses import dataclass

from .drive import _MAX, Drive, DriveError, Revision, _label

_VOTE = re.compile(
    r"!(?:approve|reject)\b|(?:承認番号|approval\s+(?:number|code|token))"
    r"\s*[:：=#]?\s*[0-9a-f]{8}\b",
    re.IGNORECASE,
)


def _check(ok: bool) -> None:
    if not ok:
        raise DriveError("Private record validation failed")


def _encode(text: str) -> bytes:
    _check(isinstance(text, str) and 0 < len(text) <= _MAX)
    try:
        data = text.encode("utf-8")
    except UnicodeError:
        raise DriveError("Invalid private document") from None
    _check(len(data) <= _MAX)
    return data


def _latest(rows: list[Revision], folder: str, name: str, author: str) -> Revision | None:
    history = sorted(
        (r for r in rows if r.case == folder and r.name == name),
        key=lambda r: r.version,
    )
    for version, row in enumerate(history, 1):
        _check(row.author == author and row.version == version)
    return history[-1] if history else None


def _expected(rows: list[Revision], folder: str, name: str, author: str) -> int:
    head = _latest(rows, folder, name, author)
    return head.version if head else 0


@dataclass(frozen=True, slots=True, repr=False)
class Proof:
    """In-memory snapshot, ordered as source then conditions."""

    revisions: tuple[Revision, Revision]
    _contents: tuple[bytes, bytes]
    _base: str

    async def verify(self, drive: Drive, channel: str) -> None:
        """Raise DriveError if either immutable revision is no longer current."""
        _check(drive._base == self._base and len(self.revisions) == len(self._contents) == 2)
        _check(self.revisions[0].id != self.revisions[1].id)
        for item in self.revisions:
            _check(item.channel == channel and item.author == drive._bot)
        for item, data in zip(self.revisions, self._contents, strict=True):
            _check(await drive.read(item) == data)
        # Check the index last to catch replacements made during either download.
        rows = await drive.list(channel)
        for item in self.revisions:
            _check(_latest(rows, item.case, item.name, drive._bot) == item)


async def save_document(drive: Drive, channel: str, folder: str, name: str, text: str) -> Revision:
    """Append to a bot-owned history using the server's version precondition."""
    data = _encode(text)
    rows = await drive.list(channel)
    expected = _expected(rows, folder, name, drive._bot)
    return await drive.put(channel, folder, name, expected, data)


async def save_approval(
    drive: Drive, channel: str, folder: str, role: str, code: str, terms: str
) -> Proof:
    """Save verbatim UTF-8 before issuing a vote. A failed pair yields no proof."""
    _label(folder)
    _label(role)
    source = f"{role}.py"
    conditions = f"{role}-実行条件.txt"
    _label(source)
    _label(conditions)
    contents = (_encode(code), _encode(terms))
    _check(not any(_VOTE.search(value) for value in (folder, role, code, terms)))
    rows = await drive.list(channel)
    source_version = _expected(rows, folder, source, drive._bot)
    terms_version = _expected(rows, folder, conditions, drive._bot)
    first = await drive.put(channel, folder, source, source_version, contents[0])
    second = await drive.put(channel, folder, conditions, terms_version, contents[1])
    proof = Proof((first, second), contents, drive._base)
    await proof.verify(drive, channel)
    return proof
