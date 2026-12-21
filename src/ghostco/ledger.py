"""Durable job state. Call recover once under the bot's startup lock."""

import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path


class Busy(RuntimeError):
    """The post was seen but cannot be queued."""


class BudgetExceeded(RuntimeError):
    """No further work can be reserved."""


@dataclass(frozen=True)
class Scope:
    site: str
    owner: str
    channel: str
    root: str


@dataclass(frozen=True)
class Job:
    job_id: str
    state: str
    created: float
    deadline: float
    updated: float
    run_id: str
    step: int
    calls: int
    event: int
    approval_deadline: float | None
    delivery_ok: bool | None
    delivery_kind: str | None


def _digest(*values: str) -> bytes:
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).digest()


@dataclass(frozen=True)
class PendingQuestion:
    job: Job
    source: bytes
    question: bytes
    edited: bool

    def from_post(self, scope: Scope, post_id: str) -> bool:
        return self.source == _digest(scope.site, scope.owner, post_id)

    def matches(self, scope: Scope, post_id: str, text: str) -> bool:
        return self.from_post(scope, post_id) and self.question == _digest(self.job.job_id, text)


def _thread(scope: Scope) -> bytes:
    return _digest(scope.site, scope.owner, scope.channel, scope.root)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (key BLOB PRIMARY KEY, job_id TEXT);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY, thread BLOB, workspace BLOB, state TEXT,
    created REAL, deadline REAL, updated REAL, run_id TEXT DEFAULT '',
    step INTEGER DEFAULT 1, calls INTEGER DEFAULT 0, event INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS by_thread ON jobs(thread);
CREATE INDEX IF NOT EXISTS by_state ON jobs(state);
CREATE TABLE IF NOT EXISTS native_threads (
    thread BLOB PRIMARY KEY, role TEXT NOT NULL, route TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS native_jobs (job_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS native_pending (
    job_id TEXT PRIMARY KEY, source BLOB NOT NULL, question BLOB NOT NULL,
    position INTEGER NOT NULL, edited INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS model_calls (
    job_id TEXT NOT NULL, seq INTEGER NOT NULL, role TEXT NOT NULL, model TEXT NOT NULL,
    outcome TEXT NOT NULL DEFAULT 'unknown', input_tokens INTEGER, output_tokens INTEGER,
    PRIMARY KEY(job_id, seq)
);
CREATE TABLE IF NOT EXISTS approvals (
    job_id TEXT, run_id TEXT, request_id TEXT, step INTEGER, digest BLOB,
    issued REAL, expires REAL, consumed REAL, decision TEXT,
    PRIMARY KEY(job_id, run_id, request_id)
);
CREATE TABLE IF NOT EXISTS submissions (
    job_id TEXT NOT NULL, step INTEGER NOT NULL, case_id TEXT NOT NULL, roster_rev INTEGER NOT NULL,
    base_ref TEXT NOT NULL, artifact_ref TEXT NOT NULL UNIQUE, submitted REAL NOT NULL,
    PRIMARY KEY(job_id, step)
);
CREATE TABLE IF NOT EXISTS deliveries (
    job_id TEXT, kind TEXT, ok INTEGER, attempted REAL
);
CREATE INDEX IF NOT EXISTS by_job ON deliveries(job_id);
"""
_ACTIVE = ("RECEIVED", "PLANNING", "WAITING", "RUNNING")
_FINAL = ("DONE", "FAILED", "CANCELLED", "EXPIRED")


class Ledger:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            with closing(sqlite3.connect(self.path)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                # A prototype database may share the file name but not the schema.
                # Never add new tables to an unrecognized ledger.
                if db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                    for table, columns in {
                        "posts": {"key", "job_id"},
                        "jobs": {
                            "job_id",
                            "workspace",
                            "thread",
                            "step",
                            "calls",
                            "event",
                            "state",
                        },
                        "approvals": {"request_id", "digest", "consumed"},
                        "deliveries": {"job_id", "ok", "attempted"},
                    }.items():
                        existing = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
                        if not columns <= existing:
                            raise ValueError("未対応の台帳です。旧受信記録を移行してください。")
                db.executescript(_SCHEMA)
        except sqlite3.Error:
            raise ValueError("台帳を開けません。保存先と形式を確認してください。") from None

    @contextmanager
    def _tx(self) -> Iterator[tuple[sqlite3.Connection, float]]:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            now = self.clock()
            db.execute(
                """UPDATE approvals SET consumed=?, decision='EXPIRED'
                          WHERE consumed IS NULL AND expires<=?""",
                (now, now),
            )
            db.execute(
                """UPDATE jobs SET state='EXPIRED', updated=?, event=event+1
                          WHERE state IN ('RECEIVED','PLANNING','WAITING') AND
                          (deadline<=? OR (state='WAITING' AND NOT EXISTS
                          (SELECT 1 FROM approvals a WHERE a.job_id=jobs.job_id
                           AND a.consumed IS NULL)))""",
                (now, now),
            )
            yield db, now

    @staticmethod
    def _job(db: sqlite3.Connection, job_id: str) -> Job:
        row = db.execute(
            """SELECT job_id,state,created,deadline,updated,run_id,step,calls,event,
            (SELECT expires FROM approvals WHERE job_id=j.job_id AND consumed IS NULL)
            AS approval_deadline FROM jobs j WHERE job_id=?""",
            (job_id,),
        ).fetchone()
        if row is None:
            raise KeyError(job_id)
        last = db.execute(
            """SELECT kind,ok FROM deliveries WHERE job_id=?
                             ORDER BY rowid DESC LIMIT 1""",
            (job_id,),
        ).fetchone()
        return Job(
            **row,
            delivery_ok=bool(last["ok"]) if last else None,
            delivery_kind=last["kind"] if last else None,
        )

    def get(self, job_id: str) -> Job:
        with self._tx() as (db, _):
            return self._job(db, job_id)

    def latest(self, scope: Scope) -> Job | None:
        with self._tx() as (db, _):
            row = db.execute(
                "SELECT job_id FROM jobs WHERE thread=? ORDER BY rowid DESC LIMIT 1",
                (_thread(scope),),
            ).fetchone()
            return self._job(db, row[0]) if row else None

    def import_posts(self, site: str, owner: str, post_ids: Iterable[str]) -> int:
        with self._tx() as (db, _):
            return db.executemany(
                "INSERT OR IGNORE INTO posts(key) VALUES(?)",
                ((_digest(site, owner, p),) for p in post_ids),
            ).rowcount

    @staticmethod
    def _binding(db: sqlite3.Connection, thread: bytes) -> tuple[str, str] | None:
        row = db.execute(
            "SELECT role,route FROM native_threads WHERE thread=?", (thread,)
        ).fetchone()
        return (row[0], row[1]) if row else None

    def latest_native_call(self, scope: Scope) -> sqlite3.Row | None:
        """A queued or canceled-before-dispatch request has no call of its own."""
        with self._tx() as (db, _):
            return db.execute(
                """SELECT c.model, c.outcome, c.input_tokens, c.output_tokens
                   FROM jobs j JOIN native_jobs n USING(job_id)
                   JOIN native_threads t ON t.thread=j.thread
                   JOIN model_calls c ON c.job_id=j.job_id AND c.role=t.role
                   WHERE j.thread=? ORDER BY c.rowid DESC LIMIT 1""",
                (_thread(scope),),
            ).fetchone()

    def native_binding(self, scope: Scope) -> tuple[str, str] | None:
        with self._tx() as (db, _):
            return self._binding(db, _thread(scope))

    @staticmethod
    def _native(db: sqlite3.Connection, job_id: str) -> bool:
        return (
            db.execute("SELECT 1 FROM native_jobs WHERE job_id=?", (job_id,)).fetchone() is not None
        )

    @staticmethod
    def _enqueue(
        db: sqlite3.Connection, now: float, key: bytes, thread: bytes, workspace: bytes | None
    ) -> Job:
        job_id = secrets.token_hex(16)
        db.execute("UPDATE posts SET job_id=? WHERE key=?", (job_id, key))
        db.execute(
            """INSERT INTO jobs(job_id,thread,workspace,state,created,deadline,updated)
               VALUES(?,?,?,'RECEIVED',?,?,?)""",
            (job_id, thread, workspace, now, now + 900, now),
        )
        return Ledger._job(db, job_id)

    def receive_native(
        self,
        scope: Scope,
        post_id: str,
        role: str,
        route: str,
        *,
        root: bool,
        waiting: str | None = None,
    ) -> Job | None:
        """Malformed requests raise ValueError. Conflicts consume the post and raise Busy."""
        if (
            role not in ("single", "research", "dev", "qa")
            or not isinstance(route, str)
            or not re.fullmatch(r"[0-9a-f]{64}", route)
            or not isinstance(post_id, str)
            or not post_id
            or not scope.root
            or root is not (post_id == scope.root)
            or (
                waiting is not None
                and (root or not isinstance(waiting, str) or not 0 < len(waiting) <= 4000)
            )
        ):
            raise ValueError("純正Botの受信条件が不正です。")
        key = _digest(scope.site, scope.owner, post_id)
        thread = _thread(scope)
        with self._tx() as (db, now):
            if not db.execute("INSERT OR IGNORE INTO posts(key) VALUES(?)", (key,)).rowcount:
                return None
            binding = self._binding(db, thread)
            if root:
                allowed = (
                    binding is None
                    and not db.execute(
                        "SELECT 1 FROM jobs WHERE thread=? LIMIT 1", (thread,)
                    ).fetchone()
                )
                if allowed:
                    db.execute(
                        "INSERT INTO native_threads(thread,role,route) VALUES(?,?,?)",
                        (thread, role, route),
                    )
            else:
                allowed = binding == (role, route)
            if allowed:
                job = self._enqueue(db, now, key, thread, None)
                db.execute("INSERT INTO native_jobs(job_id) VALUES(?)", (job.job_id,))
                if waiting is not None:
                    db.execute(
                        """INSERT INTO native_pending(job_id,source,question,position)
                           SELECT ?,?,?,COALESCE(MAX(position),0)+1 FROM native_pending""",
                        (job.job_id, key, _digest(job.job_id, waiting)),
                    )
                return job
        raise Busy("純正Botのスレッド登録が一致しません。")

    def receive(self, scope: Scope, post_id: str, workspace: str) -> Job | None:
        key = _digest(scope.site, scope.owner, post_id)
        thread = _thread(scope)
        target = _digest(os.path.normcase(str(Path(workspace).resolve())))
        with self._tx() as (db, now):
            if not db.execute("INSERT OR IGNORE INTO posts(key) VALUES(?)", (key,)).rowcount:
                return None
            busy = db.execute(
                """SELECT 1 FROM jobs WHERE (state IN
                ('RECEIVED','PLANNING','WAITING','RUNNING') AND NOT EXISTS
                (SELECT 1 FROM native_jobs n WHERE n.job_id=jobs.job_id)) OR
                (state='UNKNOWN' AND workspace=?) LIMIT 1""",
                (target,),
            ).fetchone()
            if not busy and self._binding(db, thread) is None:
                return self._enqueue(db, now, key, thread, target)
        # Commit the rejected post ID so redelivery cannot silently enqueue it.
        raise Busy("処理中または結果確認待ちです。解消後に再送してください。")

    @staticmethod
    def _set(db: sqlite3.Connection, now: float, job_id: str, state: str) -> None:
        # A started or cancelled question can never be reconstructed for another send.
        db.execute("DELETE FROM native_pending WHERE job_id=?", (job_id,))
        db.execute(
            """UPDATE jobs SET state=?,updated=?,event=event+1 WHERE job_id=?""",
            (state, now, job_id),
        )
        db.execute(
            """UPDATE approvals SET consumed=?,decision=?
                      WHERE job_id=? AND consumed IS NULL""",
            (now, state, job_id),
        )

    def pending_native(self, scope: Scope) -> list[PendingQuestion]:
        """Pending DM receipts contain neither post IDs nor question bodies."""
        with self._tx() as (db, _):
            rows = db.execute(
                """SELECT p.job_id,p.source,p.question,p.edited FROM native_pending p
                   JOIN jobs j ON p.job_id=j.job_id JOIN native_jobs n ON n.job_id=j.job_id
                   WHERE j.thread=? AND j.state='RECEIVED' AND j.calls=0
                   ORDER BY p.position""",
                (_thread(scope),),
            )
            return [
                PendingQuestion(self._job(db, row[0]), row[1], row[2], bool(row[3])) for row in rows
            ]

    def modify_native(self, scope: Scope, job_id: str, post_id: str = "", text: str = "") -> bool:
        """Replace a question with an owner's edit, or move it to the front."""
        thread = _thread(scope)
        with self._tx() as (db, _):
            if not db.execute(
                """SELECT 1 FROM native_pending p JOIN jobs j USING(job_id)
                   WHERE p.job_id=? AND j.thread=? AND j.state='RECEIVED' AND j.calls=0""",
                (job_id, thread),
            ).fetchone():
                return False
            if post_id or text:
                source = _digest(scope.site, scope.owner, post_id)
                if (
                    not post_id
                    or not text
                    or not db.execute(
                        "SELECT 1 FROM posts WHERE key=? AND job_id IS NULL", (source,)
                    ).fetchone()
                ):
                    return False
                db.execute(
                    "UPDATE native_pending SET source=?,question=?,edited=1 WHERE job_id=?",
                    (source, _digest(job_id, text), job_id),
                )
            else:
                db.execute(
                    """UPDATE native_pending SET position=(
                       SELECT MIN(position)-1 FROM native_pending) WHERE job_id=?""",
                    (job_id,),
                )
            return True

    def recover(self) -> None:
        with self._tx() as (db, now):
            db.execute(
                """DELETE FROM native_pending WHERE job_id NOT IN (
                     SELECT job_id FROM jobs JOIN native_jobs USING(job_id)
                     WHERE state='RECEIVED' AND calls=0)"""
            )
            rows = db.execute(
                """SELECT job_id,state FROM jobs WHERE state IN (?,?,?,?)
                   AND job_id NOT IN (SELECT job_id FROM native_pending)""",
                _ACTIVE,
            ).fetchall()
            for row in rows:
                state = "UNKNOWN" if row["state"] == "RUNNING" else "CANCELLED"
                self._set(db, now, row["job_id"], state)

    def _advance(
        self, job_id: str, action: str, *, role: str = "", model: str = "", limit: int = 24
    ) -> Job:
        with self._tx() as (db, now):
            job = self._job(db, job_id)
            if action not in ("begin", "call") and self._native(db, job_id):
                raise RuntimeError("純正Botはモデル回答専用です。")
            if job.state != "EXPIRED":
                expected = {"begin": "RECEIVED", "executed": "RUNNING"}.get(action, "PLANNING")
                if job.state != expected:
                    raise RuntimeError("ジョブの状態が一致しません")
                if action == "call":
                    if job.calls >= 24:
                        raise BudgetExceeded("モデル呼び出し上限です")
                    if role:
                        count = db.execute(
                            "SELECT count(*) FROM model_calls WHERE job_id=? AND role=?",
                            (job_id, role),
                        ).fetchone()[0]
                        if count >= limit:
                            raise BudgetExceeded(f"{role} の呼び出し上限です")
                        db.execute(
                            "INSERT INTO model_calls(job_id,seq,role,model) VALUES(?,?,?,?)",
                            (job_id, job.calls + 1, role, model),
                        )
                    db.execute("UPDATE jobs SET calls=calls+1 WHERE job_id=?", (job_id,))
                if action == "step":
                    if job.step >= 5:
                        raise BudgetExceeded("工程数の上限です")
                    db.execute("UPDATE jobs SET step=step+1 WHERE job_id=?", (job_id,))
                state = "EXPIRED" if now >= job.deadline else "PLANNING"
                self._set(db, now, job_id, state)
                return self._job(db, job_id)
        raise BudgetExceeded("ジョブの期限に達しました")

    def begin(self, job_id: str) -> Job:
        return self._advance(job_id, "begin")

    def reserve_call(self, job_id: str, *, role: str = "", model: str = "", limit: int = 24) -> Job:
        return self._advance(job_id, "call", role=role, model=model, limit=limit)

    def finish_call(
        self, job_id: str, seq: int, outcome: str, tokens: tuple[int | None, int | None]
    ) -> None:
        with self._tx() as (db, _):
            db.execute(
                """UPDATE model_calls SET outcome=?, input_tokens=?, output_tokens=?
                   WHERE job_id=? AND seq=? AND outcome='unknown'""",
                (outcome, *tokens, job_id, seq),
            )

    def call_history(self, job_id: str) -> tuple[int, list[sqlite3.Row]]:
        with self._tx() as (db, _):
            return self._job(db, job_id).calls, db.execute(
                "SELECT * FROM model_calls WHERE job_id=? ORDER BY seq", (job_id,)
            ).fetchall()

    def advance(self, job_id: str) -> Job:
        return self._advance(job_id, "step")

    def submit(
        self,
        job_id: str,
        step: int,
        case_id: str,
        roster_rev: int,
        base_ref: str,
        artifact_ref: str,
        *,
        final: bool = False,
    ) -> Job:
        if not (
            1 <= step <= 5
            and re.fullmatch(r"C-[a-f0-9]{24}", case_id)
            and roster_rev > 0
            and re.fullmatch(r"B[a-f0-9]{63}", base_ref)
            and re.fullmatch("RPTPT"[step - 1] + r"[a-f0-9]{63}", artifact_ref)
            and (step in (3, 5) if final else step < 5)
        ):
            raise ValueError("工程または成果物の参照が不正です。")
        with self._tx() as (db, now):
            job = self._job(db, job_id)
            if self._native(db, job_id):
                raise RuntimeError("純正Botはモデル回答専用です。")
            if job.state == "EXPIRED":
                raise BudgetExceeded("工程の期限に達しました。")
            previous = db.execute(
                "SELECT case_id, roster_rev, base_ref FROM submissions WHERE job_id=? ORDER BY step",
                (job_id,),
            ).fetchall()
            if (
                job.state != "PLANNING"
                or job.step != step
                or len(previous) != step - 1
                or any(tuple(row) != (case_id, roster_rev, base_ref) for row in previous)
            ):
                raise ValueError("工程、名簿または基準版が一致しません。")
            db.execute(
                "INSERT INTO submissions VALUES (?,?,?,?,?,?,?)",
                (job_id, step, case_id, roster_rev, base_ref, artifact_ref, now),
            )
            db.execute(
                "UPDATE jobs SET step=?,updated=?,event=event+1 WHERE job_id=?",
                (step if final else step + 1, now, job_id),
            )
            return self._job(db, job_id)

    def artifacts(self, job_id: str) -> tuple[str, ...]:
        with self._tx() as (db, _):
            return tuple(
                row[0]
                for row in db.execute(
                    "SELECT artifact_ref FROM submissions WHERE job_id=? ORDER BY step", (job_id,)
                )
            )

    def executed(self, job_id: str) -> Job:
        return self._advance(job_id, "executed")

    def issue(self, job_id: str, run_id: str, request_id: str, code: str, context: str = "") -> str:
        if not run_id or not request_id or not code.strip() or len(code) > 8000:
            raise ValueError("承認要求が不正です")
        with self._tx() as (db, now):
            job = self._job(db, job_id)
            if self._native(db, job_id):
                raise RuntimeError("純正Botはモデル回答専用です。")
            if job.state == "PLANNING":
                token = secrets.token_hex(4)
                self._set(db, now, job_id, "WAITING")
                db.execute("UPDATE jobs SET run_id=? WHERE job_id=?", (run_id, job_id))
                db.execute(
                    """INSERT INTO approvals VALUES(?,?,?,?,?,?,?,NULL,NULL)""",
                    (
                        job_id,
                        run_id,
                        request_id,
                        job.step,
                        _digest(token, code, context),
                        now,
                        min(now + 300, job.deadline),
                    ),
                )
                return token
        if job.state == "EXPIRED":
            raise BudgetExceeded("ジョブの期限に達しました")
        raise RuntimeError("承認要求を発行できません")

    def decide(
        self,
        scope: Scope,
        job_id: str,
        token: str,
        approve: bool,
        run_id: str,
        request_id: str,
        code: str,
        context: str = "",
    ) -> bool:
        with self._tx() as (db, now):
            if self._native(db, job_id):
                return False
            changed = db.execute(
                """UPDATE approvals SET consumed=?,decision=?
                WHERE job_id=? AND run_id=? AND request_id=? AND digest=?
                AND consumed IS NULL AND expires>? AND EXISTS (
                    SELECT 1 FROM jobs j WHERE j.job_id=approvals.job_id AND j.thread=?
                    AND j.run_id=approvals.run_id AND j.step=approvals.step
                    AND j.state='WAITING' AND j.deadline>?)""",
                (
                    now,
                    "APPROVE" if approve else "REJECT",
                    job_id,
                    run_id,
                    request_id,
                    _digest(token, code, context),
                    now,
                    _thread(scope),
                    now,
                ),
            ).rowcount
            if changed:
                self._set(db, now, job_id, "RUNNING" if approve else "PLANNING")
            return bool(changed)

    def finish(self, job_id: str, state: str) -> Job:
        if state not in (*_FINAL, "UNKNOWN"):
            raise ValueError("終了状態が不正です")
        with self._tx() as (db, now):
            job = self._job(db, job_id)
            if job.state in _ACTIVE:
                self._set(db, now, job_id, state)
            return self._job(db, job_id)

    def stop(self, job_id: str) -> Job:
        with self._tx() as (db, now):
            job = self._job(db, job_id)
            if job.state in _ACTIVE:
                state = "UNKNOWN" if job.state == "RUNNING" else "CANCELLED"
                self._set(db, now, job_id, state)
            return self._job(db, job_id)

    def reconcile(self, job_id: str, run_id: str, state: str) -> bool:
        """Caller must have confirmed the outcome with the host."""
        with self._tx() as (db, now):
            job = self._job(db, job_id)
            if job.state != "UNKNOWN" or not run_id or job.run_id != run_id or state not in _FINAL:
                return False
            self._set(db, now, job_id, state)
            return True

    def delivery(self, job_id: str, kind: str, ok: bool) -> None:
        with self._tx() as (db, now):
            self._job(db, job_id)
            db.execute("INSERT INTO deliveries VALUES(?,?,?,?)", (job_id, kind, int(ok), now))
