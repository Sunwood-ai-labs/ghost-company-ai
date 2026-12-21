"""Compare a declared set of Commons reads with the bytes available at handoff.

Loaded as ghostco_review by the trusted operator's isolated script interpreter.
Names of reviewers are assigned by the caller, not authenticated identities.
"""

import hashlib
import re
import unicodedata

_MAX_BYTES = 512 * 1024  # The pinned CommonsSpace limit.
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)", re.IGNORECASE)


def _key(reviewer, path):
    if (
        type(reviewer) is not str
        or not re.fullmatch(r"[\w-]{1,64}", reviewer)
        or type(path) is not str
        or not 1 <= len(path) <= 240
        or any(c in '\\:*?"<>|' or unicodedata.category(c).startswith("C") for c in path)
        or any(
            not part or part.strip() != part or part.endswith(".") or _RESERVED.match(part)
            for part in path.split("/")
        )
    ):
        raise ValueError("資料か担当の指定が正しくありません。")
    return reviewer, path


class IncompleteReview(ValueError):
    """One-based positions in the original assignment list. No private filenames."""

    def __init__(self, unread, changed, unavailable):
        self.unread = tuple(unread)
        self.changed = tuple(changed)
        self.unavailable = tuple(unavailable)
        reasons = [
            label + " " + ", ".join(map(str, positions))
            for label, positions in (
                ("未取得", unread),
                ("変更あり", changed),
                ("取得不能", unavailable),
            )
            if positions
        ]
        super().__init__("資料を再確認してください。" + " / ".join(reasons))


class SourceReview:
    """One in-memory review bound to a single trusted Commons reader."""

    def __init__(self, space, required):
        if type(required) not in (list, tuple) or not 1 <= len(required) <= 64:
            raise ValueError("確認する資料は1〜64件で指定してください。")
        self._reader = space.read_file
        planned = []
        seen = set()
        for pair in required:
            if type(pair) not in (tuple, list) or len(pair) != 2:
                raise ValueError("担当と資料の組を指定してください。")
            key = _key(*pair)
            normalized = tuple(unicodedata.normalize("NFC", part).casefold() for part in key)
            if normalized in seen:
                raise ValueError("同じ担当と資料の指定が重複しています。")
            seen.add(normalized)
            planned.append(key)
        self._required = tuple(planned)
        self._reads = {}

    def _fetch(self, path: str) -> tuple[str, str] | None:
        # The SDK may replace undecodable bytes with U+FFFD. Check the exact raw
        # file size and digest before treating a decoded string as a full read.
        try:
            row = self._reader(path)
            if (
                isinstance(row, dict)
                and type(row.get("sha256")) is str
                and row.get("path") == path
                and "content_b64" not in row
                and type(row.get("content")) is str
                and type(row.get("size")) is int
                and 0 <= row["size"] <= _MAX_BYTES
                and len(row["content"]) <= row["size"]
                and "\0" not in row["content"]
            ):
                raw = row["content"].encode("utf8")
                digest = hashlib.sha256(raw).hexdigest()
                if len(raw) == row["size"] and digest == row.get("sha256"):
                    return row["content"], digest
        except (OSError, RuntimeError, ValueError, KeyError, TypeError):
            pass
        return None

    def read(self, reviewer: str, path: str) -> str:
        """Read a declared document. Even a failed refresh invalidates the prior read."""
        key = _key(reviewer, path)
        if key not in self._required:
            raise ValueError("確認対象の担当と資料が一致しません。")
        self._reads.pop(key, None)
        result = self._fetch(path)
        if result is None:
            raise ValueError("資料の本文を取得できませんでした。")
        text, digest = result
        self._reads[key] = digest
        return text

    def require_current(self) -> tuple[str, ...]:
        """Return the checked text in assignment order, or raise IncompleteReview.

        Reads are sequential. Reuse the returned snapshot for the handoff, never
        reopen the paths on the assumption that the files cannot change again.
        """
        unread, changed, unavailable = [], [], []
        current = {}
        contents = []
        for index, key in enumerate(self._required, 1):
            if key not in self._reads:
                unread.append(index)
                continue
            path = key[1]
            if path not in current:
                current[path] = self._fetch(path)
            result = current[path]
            if result is None:
                unavailable.append(index)
            elif result[1] != self._reads[key]:
                changed.append(index)
            else:
                contents.append(result[0])
                continue
            del self._reads[key]
        if unread or changed or unavailable:
            raise IncompleteReview(unread, changed, unavailable)
        return tuple(contents)
