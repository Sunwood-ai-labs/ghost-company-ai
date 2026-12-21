"""Native Commons routing with synchronous ASP fan-out and a recording model."""

import json
import os
import sys
from contextlib import ExitStack, closing
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from harness.runtime.decision.model import USAGE, ChatReply
from harness_agent.memory.state import Identity
from harness_agent.places.commons import CommonsSpace
from harness_agent.runtime.life import Life
from harness_agent.tree.tree_git import git_available

MEMBERS = ("research", "build", "check")
ROOM = "desk"


class Recorder:
    model = "routing-probe"

    def __init__(self):
        self.prompts = []

    def complete(self, system, messages, **kwargs):
        self.prompts.append(json.dumps(messages, ensure_ascii=False))
        return ChatReply(text="received", usage=dict(USAGE))


def receive(life, model, entry):
    with patch.object(
        life.contagion, "record_llm_wake", wraps=life.contagion.record_llm_wake
    ) as wake:
        report = _dispatch(life, model, entry)
        return {**report, "llm_wakes": wake.call_count}


def _dispatch(life, model, entry):
    before = len(model.prompts)
    previous = life.chats.find("commons", f"room:{ROOM}")
    offset = len(life.chats.read(previous)) if previous else 0
    decisions = []
    route = life._route

    def record(chat, event):
        taken = route(chat, event)
        decisions.append((taken or {}).get("node"))
        return taken

    # Defer worker startup so the actual queue and the durable chat log can be compared.
    with patch.object(life, "_route", record), patch.object(Thread, "start"):
        life._event("commons", entry)
    chat = life.chats.find("commons", f"room:{ROOM}")
    data = entry["data"]
    rows = life.chats.read(chat)[offset:]
    (receipt,) = [
        row
        for row in rows
        if row.get("kind") == "commons.message" and row["data"]["id"] == data["id"]
    ]
    jobs = [job for queue in life.queues.values() for job in queue]
    queued = [row["job"] for row in rows if row["event"] in ("queued", "wake_queued")]
    if queued != [job.id for job in jobs] or len(life._queued) != len(jobs):
        raise AssertionError((queued, jobs))
    if jobs:
        (job,) = jobs
        if job.chat != chat or job.kind != "wake" or life._next(chat) is not job:
            raise AssertionError("unexpected job")
        with patch.object(life, "_next", side_effect=[job, None]):
            life._work(chat)
        # Shared-room wakes save a private completion unless a send tool was used.
        notes = [r.get("note") for r in life.chats.read(chat)[offset:] if r["event"] == "done"]
        if (
            not job.result
            or job.result.get("chat") != chat
            or notes != ["received"]
            or any(key in job.result for key in ("error", "interrupted", "skipped"))
        ):
            raise AssertionError((job.result, notes))
    if life._queued or any(life.queues.values()):
        raise AssertionError("pending jobs")
    prompts = model.prompts[before:]
    if any(data["text"] not in prompt for prompt in prompts):
        raise AssertionError("missing owner text")
    return {
        "addressed": receipt["addressed"],
        "decisions": decisions,
        "jobs": len(queued),
        "calls": len(prompts),
    }


def _close_sessions(life):
    for session in list(life.sessions.values()):
        session.close()


def exercise():
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise ValueError("isolated native child required")
    for key in ("HOME", "USERPROFILE", "HARNESS_HOME", "HARNESS_DATA"):
        path = Path(os.environ[key])
        if not path.is_absolute() or not path.resolve().is_relative_to(Path.cwd()):
            raise ValueError("disposable home required")
    if git_available():
        raise RuntimeError("Git must be absent")
    # Avoid the optional OS login and source revision subprocess probes.
    with ExitStack() as stack, patch("harness.host.login.autostart", return_value=False):
        stack.enter_context(
            patch("harness.core.trace.git_revision", return_value={"commit": None, "dirty": None})
        )
        space = stack.enter_context(closing(CommonsSpace(Path(os.environ["HARNESS_DATA"]) / "lab")))
        space.ensure_room(ROOM)
        members = {}
        for name in MEMBERS:
            model = Recorder()
            life = Life(
                Identity(name), model=lambda m=model: m, commons_space=space, orient_on_start=False
            )
            stack.callback(life.chats.close)
            stack.callback(_close_sessions, life)
            space.register_member(name, name)
            members[name] = (life, model)
        rounds = []
        for target in MEMBERS:
            # Replace only the wire broadcast. No recipient filtering in the transport.
            with patch.object(space, "_emit_asp") as emit:
                message = space.post_message(
                    ROOM,
                    f"@{target} confirm ticket {target}-42",
                    sender_id="owner",
                    sender_name="Owner",
                    from_owner=True,
                )
            (frame,) = [call for call in emit.call_args_list if call.args[0] == "commons.message"]
            kind, data = frame.args
            if (
                not space.verify_owner_message(ROOM, message["id"])
                or data["id"] != message["id"]
                or data["mentions"] != [target]
                or data["addressed"]
            ):
                raise AssertionError(data)
            entry = {"type": kind, "data": data, "source": frame.kwargs.get("source") or "outside"}
            observed = {}
            for name, (life, model) in members.items():
                observed[name] = receive(life, model, entry)
                expected = name == target
                if observed[name] != {
                    "addressed": expected,
                    "decisions": ["named" if expected else "commons_sidebar_quiet"],
                    "jobs": int(expected),
                    "calls": int(expected),
                    "llm_wakes": int(expected),
                }:
                    raise AssertionError((target, name, observed))
            rounds.append({"target": target, "message": message["id"], "receivers": observed})
        return {"room": ROOM, "rounds": rounds}
