"""Follow a real delegated Life turn through its private worker receipt."""

import json
import os
import time
from pathlib import Path
from unittest.mock import patch

_PROMPT = "Return the fixture identifier from job GB-32."
_ANSWER = "Fixture identifier: cedar-4705"


def _check(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def _delivery(chats, chat, job):
    deadline = time.monotonic() + 8
    for _ in range(64):
        seen = chats.chat_version("main")
        rows = [
            row
            for row in chats.read("main")
            if row.get("event") == "child_chat"
            and row.get("child") == chat
            and row.get("kind") == "worker_receipt"
        ]
        if rows:
            (row,) = rows
            return row
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        chats.wait_chat_change("main", seen, timeout=remaining)
    raise RuntimeError(f"missing parent receipt: {job.result!r}")


def exercise():
    for key in ("HOME", "USERPROFILE", "HARNESS_DATA", "HARNESS_HOME"):
        path = Path(os.environ.get(key, ""))
        if not path.is_absolute() or not path.resolve().is_relative_to(Path.cwd()):
            raise ValueError("disposable native lab required")

    from harness.runtime.decision.model import ScriptedChat
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life
    from harness_agent.runtime.worker import WorkerPolicyError

    denied = []

    class Model(ScriptedChat):
        def complete(self, system, messages, **options):
            _check(_PROMPT in json.dumps(messages), "missing delegated prompt")
            _check(life.current.get(chat) is job, "wrong running job")
            nested = life.spawn_worker(chat, title="Nested", prompt="Must not run", mode="plan")
            _check(nested.get("ok") is False, nested)
            denied.append(nested["reason"])
            return super().complete(system, messages, **options)

    model = Model([_ANSWER], waits=False)
    with patch("harness.core.trace.git_revision", return_value={"commit": None, "dirty": None}):
        life = Life(Identity("delegate"), model=lambda: model, orient_on_start=False)
        try:
            # Hold the queue lock only until the job and its identity are captured.
            with life._ready:
                child = life.spawn_worker(
                    "main",
                    title="Fixture lookup",
                    prompt=_PROMPT,
                    mode="plan",
                    max_calls=2,
                    max_seconds=8,
                )
                _check(child.get("ok"), child)
                chat = child["chat"]
                (job,) = life.queues[chat]
            row = _delivery(life.chats, chat, job)
            meta = life.chats.meta(chat)
            _check(
                job.kind == "delegated"
                and job.data["from_chat"] == "main"
                and job.id == meta["delegated_job_id"] == meta["delegated_notified_job_id"]
                and not meta["delegated_pending"]
                and meta["parent_chat"] == "main"
                and job.result.get("answer") == _ANSWER,
                job.result,
            )
            _check(denied == ["worker_cannot_spawn"] and model.calls == 1, denied)
            registry = life.worker_registry
            ref = row["raw_evidence_ref"]
            try:
                registry.read_raw_evidence(ref, trust="external_shared")
            except WorkerPolicyError as error:
                _check(error.reason == "worker_evidence_denied", error)
                evidence_denial = error.reason
            else:
                raise RuntimeError("shared audience read private evidence")
            evidence = registry.read_raw_evidence(ref, trust="private_owner")
            receipt = evidence["receipt"]
            _check(
                row["state"] == "done"
                and row["relation"] == "worker"
                and receipt["exit_status"] == "completed"
                and receipt["host_minted"]
                and receipt["parent_chat"] == "main"
                and receipt["chat_id"] == chat
                and receipt["worker_id"]
                == row["worker_id"]
                == child["worker_id"]
                == meta["worker_id"]
                and receipt["receipt_id"] == row["receipt_id"] == evidence["receipt_id"]
                and receipt["raw_evidence_ref"] == ref == evidence["ref_id"]
                and receipt["verified"] is row["verified"] is False
                and evidence["content"] == _ANSWER
                and not evidence["truncated"]
                and _ANSWER not in json.dumps(life.chats.read("main")),
                "worker evidence or parent delivery mismatch",
            )
            return {
                "model": "ScriptedChat",
                "model_calls": model.calls,
                "parent": receipt["parent_chat"],
                "chat": chat,
                "worker_id": row["worker_id"],
                "job_id": job.id,
                "receipt_id": row["receipt_id"],
                "raw_evidence_ref": ref,
                "state": row["state"],
                "exit_status": receipt["exit_status"],
                "verified": row["verified"],
                "private_answer": evidence["content"],
                "nested_spawn": denied[0],
                "shared_read": evidence_denial,
            }
        finally:
            life.close()
