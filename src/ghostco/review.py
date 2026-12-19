"""Inspect a locally sealed TeamCase revision without materializing its files."""

import base64
import difflib
import hashlib
import json
import re
import sqlite3
import stat
from contextlib import closing
from pathlib import Path

from .team import _MAX, _canonical, _identifier, _safe_name, _unique


def _check(condition: object) -> None:
    if not condition:
        raise ValueError("案件・提出版・検査記録の整合性を確認できません。")


def _plain(path: Path, directory: bool = False) -> None:
    info = path.lstat()
    _check(not getattr(info, "st_file_attributes", 0) & 1024)
    if directory:
        _check(stat.S_ISDIR(info.st_mode))
    else:
        _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 2 * _MAX)


def _locate(home: Path, patch_ref: str) -> Path:
    root = home / "cases"
    _plain(root, directory=True)
    matches = []
    for directory in root.glob("case-*"):
        _plain(directory, directory=True)
        if (directory / (patch_ref + ".json")).exists():
            matches.append(directory)
    _check(len(matches) == 1)
    return matches[0]


def _chain(directory: Path, job_id: str, patch_ref: str) -> dict:
    records = {}
    paths = set(directory.glob("*.json"))
    _check(3 <= len(paths) <= 6)
    for path in paths:
        _plain(path)
        raw = path.read_bytes()
        ref = path.stem
        _check(ref[1:] == hashlib.sha256(raw).hexdigest()[:63])
        record = json.loads(raw, object_pairs_hook=_unique)
        _check(isinstance(record, dict) and raw == _canonical(record))
        step = record["step"]
        _check(type(step) is int and 0 <= step < len(paths) and step not in records)
        _check(record["kind"] == ref[0] == "BRPTPT"[step])
        _check(record["job_id"] == job_id and isinstance(record["payload"], dict))
        records[step] = (ref, record)

    base, first = records[0]
    _identifier(first["case_id"])
    _identifier(first["project_id"])
    _check(type(first["roster_rev"]) is int and first["roster_rev"] > 0)
    for step in range(1, len(records)):
        _, record = records[step]
        previous, prior = records[step - 1]
        payload = record["payload"]
        _check(all(record[k] == first[k] for k in ("case_id", "project_id", "roster_rev")))
        _check(type(record["roster_rev"]) is int)
        _check(payload["base_ref"] == base and payload["previous"] == previous)
        checks = payload["checks"]
        _check(isinstance(checks, list) and len(set(checks)) == len(checks) <= 16)
        _check(all(re.fullmatch("[A-Z][A-Z0-9_]{0,47}", c) for c in checks))
        if record["kind"] == "T":
            _check(payload["patch_ref"] == previous and checks == prior["payload"]["checks"])
            _check(type(payload["passed"]) is bool)
            _check(not payload["passed"] or step == len(records) - 1)
    if records[4 if len(records) >= 5 else 2][0] != patch_ref:
        raise ValueError("最新の提出版を指定してください。")
    _check(set(directory.glob("*.json")) == paths)
    return records


def _escape(text: str) -> str:
    return "".join(c if c.isprintable() and c != "\\" else ascii(c)[1:-1] for c in text)


def _diff(name: str, before: bytes | None, after: bytes | None) -> str:
    old, new = before or b"", after or b""
    if b"\0" in old or b"\0" in new:
        return "バイナリ（内容は非表示）"
    try:
        left, right = old.decode(), new.decode()
    except UnicodeDecodeError:
        return "バイナリ（内容は非表示）"
    if len(old) + len(new) > 65536 or left.count("\n") + right.count("\n") > 3000:
        return "サイズ上限のため差分を省略"
    lines = difflib.unified_diff(
        left.splitlines(True),
        right.splitlines(True),
        "a/" + name if before is not None else "/dev/null",
        "b/" + name if after is not None else "/dev/null",
    )
    output = []
    for line in lines:
        output.append(_escape(line.removesuffix("\n")))
        if not line.endswith("\n"):
            output.append(r"\ No newline at end of file")
    return "\n".join(output) or "空ファイル"


def _render(records: dict) -> str:
    base, first = records[0]
    step = 4 if len(records) >= 5 else 2
    patch, record = records[step]
    qa = "結果なし（未実施または未記録）"
    if step + 1 in records:
        test, result = records[step + 1]
        qa = ("合格" if result["payload"]["passed"] else "不合格") + " " + test
    files = first["payload"]["files"]
    changed = record["payload"]["changed"]
    deleted = record["payload"]["deleted"]
    _check(isinstance(files, dict) and isinstance(changed, dict) and isinstance(deleted, list))
    _check(deleted == sorted(set(deleted)) and set(deleted) <= files.keys())
    _check(changed.keys().isdisjoint(deleted))
    names = sorted(set(changed).union(deleted))
    _check(0 < len(names) <= 8192)
    header = [
        f"案件 {first['case_id']}　ジョブ {first['job_id']}　工程 {step}",
        f"基準版 {base}",
        f"提出版 {patch}",
        f"QA {qa}",
        f"変更ファイル {len(names)}件",
    ]
    details = []
    total = 0
    for name in names:
        _check(_safe_name(name))
        old = base64.b64decode(files[name], validate=True) if name in files else None
        new = base64.b64decode(changed[name], validate=True) if name in changed else None
        _check(old != new)
        action = "削除" if new is None else "追加" if old is None else "更新"
        header.append(f"{action} {_escape(name)}")
        if total < 24000:
            detail = _diff(name, old, new)
            if not detail.startswith("--- "):
                detail = _escape(name) + "　" + detail
            total += len(detail) + 1
            details.append(detail)
    summary = "\n".join(header)
    if len(summary) > 8000:
        summary = summary[:8000] + "\n…一覧の続きは省略"
    diff = "\n".join(details)
    if total >= 24000:
        diff = diff[:24000] + "\n…差分の続きは省略"
    return summary + "\n\n" + diff


def _match_ledger(home: Path, job_id: str, records: dict) -> None:
    ledger = home / "data/ledger.sqlite3"
    # Normal Ledger queries may expire active approvals, even on a status read.
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            """SELECT step,case_id,roster_rev,base_ref,artifact_ref
               FROM submissions WHERE job_id=? ORDER BY step""",
            (job_id,),
        ).fetchall()
    base, origin = records[0]
    _check(
        rows
        == [
            (step, origin["case_id"], origin["roster_rev"], base, records[step][0])
            for step in range(1, len(records))
        ]
    )


def review(home: Path, job_id: str, patch_ref: str, *, require_submitted: bool = False) -> str:
    """Read the latest submitted patch for the exact stored job ID."""
    _identifier(job_id)
    _check(isinstance(patch_ref, str) and re.fullmatch("P[0-9a-f]{63}", patch_ref))
    try:
        directory = _locate(home, patch_ref)
        records = _chain(directory, job_id, patch_ref)
        if require_submitted:
            _match_ledger(home, job_id, records)
        return _render(records)
    except (
        OSError,
        KeyError,
        TypeError,
        RecursionError,
        UnicodeError,
        json.JSONDecodeError,
        sqlite3.Error,
    ) as exc:
        raise ValueError("提出版の記録を読み取れません。") from exc
