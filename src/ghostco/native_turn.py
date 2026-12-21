"""Private stdin/stdout bridge. Run only in an isolated, per-thread upstream interpreter."""

from __future__ import annotations

import json
import os
import re
import sys
from contextlib import closing
from itertools import pairwise
from pathlib import Path

_OWNER = re.compile(r"^\[\d{4}-\d\d-\d\d \d\d:\d\d \| owner\] ")
_DECISION = re.compile(r"!(?:approve|reject|adopt|decline|revise)\b", re.IGNORECASE)


def _deny(event, args):
    if event.startswith(
        ("socket.", "subprocess.", "os.exec", "os.spawn", "os.system", "os.startfile")
    ):
        # Upstream probes Git and OS service availability on initialization.
        # An absent executable is its supported offline path.
        raise FileNotFoundError("unavailable in private conversation")


def _pairs(rows):
    """Use only complete owner/assistant pairs from the upstream chat, never tools or ambient text."""
    pairs = []
    for question, answer in pairwise(rows):
        text = question.get("content")
        reply = answer.get("content")
        if (
            question.get("role") == "user"
            and isinstance(text, str)
            and _OWNER.match(text)
            and answer.get("role") == "assistant"
            and isinstance(reply, str)
            and reply.strip()
        ):
            pairs.append([_OWNER.sub("", text, count=1), reply])
    last = []
    size = 0
    for pair in reversed(pairs[-15:]):
        size += sum(len(item) for item in pair)
        if size > 12000:
            break
        last.append(pair)
    return list(reversed(last))


def emit(value):
    print(json.dumps(value, ensure_ascii=True, separators=(",", ":")), flush=True)


def read():
    data = sys.stdin.buffer.readline(65537)
    if len(data) > 65536 or not data.endswith(b"\n"):
        raise ValueError("invalid input")
    return json.loads(data)


class ConversationModel:
    model = "ghostco-owner"
    calls = 0
    answer = None

    def complete(self, system, messages, **options):
        from harness.runtime.decision.model import USAGE, ChatReply
        from harness.runtime.decision.protocol import looks_like_action

        if self.calls:
            raise ValueError("one model turn only")
        self.calls += 1
        emit({"history": _pairs(self.session.state.get("messages") or [])})
        text = read()
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text) > 4000
            or "<" in text
            or "\0" in text
            or _DECISION.search(text)
            or looks_like_action(text)
        ):
            raise ValueError("not an answer")
        self.answer = text.strip()
        # Deliberately build a text-only reply. Native tool calls, programs,
        # internal account IDs and environment instructions never cross this pipe.
        return ChatReply(text=self.answer, usage=dict(USAGE))


def main():
    root = Path.cwd()
    if not (
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and root == Path(os.environ["HOME"])
        and root / "packages" == Path(os.environ["HARNESS_HOME"])
        and root / "harness" == Path(os.environ["HARNESS_DATA"])
    ):
        raise ValueError("private home required")
    sys.addaudithook(_deny)
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.session import Session

    req = read()
    if (
        isinstance(req, dict)
        and set(req) == {"role", "note"}
        and req["role"] in ("single", "research", "dev", "qa")
    ):
        import runpy

        manage = runpy.run_path(str(Path(__file__).with_name("native_notes.py")))["manage"]
        with closing(Session(Identity(req["role"]), None, session="mattermost")) as session:
            message = manage(session, req["note"])
        emit({"note": message})
        return
    role, text = req["role"], req["text"]
    if (
        role not in ("single", "research", "dev", "qa")
        or not isinstance(text, str)
        or not 0 < len(text) <= 4000
        or not text.strip()
    ):
        raise ValueError("invalid request")
    relay = ConversationModel()
    with closing(Session(Identity(role), relay, session="mattermost", max_calls=2)) as session:
        relay.session = session
        result = session.turn(text)
        if relay.calls != 1 or not relay.answer or result != relay.answer:
            raise ValueError("incomplete turn")
    emit({"answer": result})


if __name__ == "__main__":
    main()
