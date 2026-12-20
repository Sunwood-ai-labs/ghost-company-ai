"""Record owner preferences only. No patch is applied or executed."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .ledger import Ledger, Scope, _thread
from .review import _chain, _locate, review

_SCHEMA = """
CREATE TABLE IF NOT EXISTS patch_decisions (
    job_id TEXT PRIMARY KEY NOT NULL,
    patch_ref TEXT NOT NULL,
    qa_ref TEXT NOT NULL,
    choice TEXT NOT NULL CHECK(choice IN ('adopt','decline','revise')),
    recorded REAL NOT NULL
)
"""


@contextmanager
def _current(
    ledger: Ledger, scope: Scope
) -> Iterator[tuple[sqlite3.Connection, float, sqlite3.Row | None]]:
    try:
        with ledger._tx() as (db, now):
            job = db.execute(
                "SELECT job_id, state, step FROM jobs WHERE thread=? ORDER BY rowid DESC LIMIT 1",
                (_thread(scope),),
            ).fetchone()
            yield db, now, job
    except (
        sqlite3.Error,
        OSError,
        KeyError,
        TypeError,
        RuntimeError,
        OverflowError,
        AttributeError,
    ) as exc:
        raise ValueError("案件または提出記録を確認できません。") from exc


def _inspect(
    db: sqlite3.Connection, job: sqlite3.Row | None, ledger: Ledger, home: Path
) -> tuple[str, str, str]:
    if not job or job["state"] != "DONE" or job["step"] not in (3, 5):
        raise ValueError("直近の案件に完了した修正案がありません。")
    home = home.resolve()
    if ledger.path.resolve() != home / "data/ledger.sqlite3":
        raise ValueError("提出先の台帳が一致しません。")
    job_id, step = job["job_id"], job["step"]
    refs = db.execute(
        "SELECT artifact_ref FROM submissions WHERE job_id=? ORDER BY step", (job_id,)
    ).fetchall()
    if len(refs) != step:
        raise ValueError("Dev・QA の提出記録が揃っていません。")
    patch, qa = refs[-2][0], refs[-1][0]
    text = review(home, job_id, patch, require_submitted=True)
    # Check structured, sealed evidence against the locked ledger, never presentation text.
    records = _chain(_locate(home, patch), job_id, patch)
    if [records[i][0] for i in range(1, len(records))] != [row[0] for row in refs]:
        raise ValueError("提出版が一致しません。")
    result = records[step][1]["payload"]
    if result["passed"] is not True or not result["checks"]:
        raise ValueError("最新の修正案の QA 合格を確認できません。")
    return patch, qa, text


def inspect_patch(ledger: Ledger, home: Path, scope: Scope) -> tuple[str, str]:
    with _current(ledger, scope) as (db, _, job):
        patch, _, text = _inspect(db, job, ledger, home)
        return patch, text


def decide(ledger: Ledger, home: Path, scope: Scope, patch_ref: str, choice: str) -> str:
    if not isinstance(choice, str) or choice not in ("adopt", "decline", "revise"):
        raise ValueError("判断の種類が不正です。")
    if not isinstance(patch_ref, str) or len(patch_ref) != 64:
        raise ValueError("提出版の参照を省略せずに指定してください。")
    with _current(ledger, scope) as (db, now, job):
        patch, qa, _ = _inspect(db, job, ledger, home)
        if patch_ref != patch:
            raise ValueError("最新の提出版を指定してください。")
        db.execute(_SCHEMA)
        row = db.execute(
            "SELECT patch_ref, qa_ref, choice FROM patch_decisions WHERE job_id=?",
            (job["job_id"],),
        ).fetchone()
        if row is None:
            db.execute(
                "INSERT INTO patch_decisions(job_id, patch_ref, qa_ref, choice, recorded) "
                "VALUES (?, ?, ?, ?, ?)",
                (job["job_id"], patch, qa, choice, now),
            )
        elif tuple(row) != (patch, qa, choice):
            raise ValueError("記録済みの判断は変更できません。")
        return choice


def decision(ledger: Ledger, scope: Scope) -> str:
    with _current(ledger, scope) as (db, _, job):
        if not job:
            return ""
        db.execute(_SCHEMA)
        row = db.execute(
            "SELECT choice FROM patch_decisions WHERE job_id=?", (job["job_id"],)
        ).fetchone()
        return row[0] if row else ""
