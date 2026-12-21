"""Run a bounded real-clock wake and one Commons handoff in a disposable native home.

Only the short synthetic question for each role crosses the parent pipe. The parent
can use a verified local Ollama model or an explicitly labelled test callback.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import time
from contextlib import ExitStack, closing
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch

ROLES = ("timer", "sales", "stock", "buyer", "check", "desk")
WHEN = "24 lamps needed. 17 have passed inspection. How many additional lamps are needed? Return a single integer."


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def _guard(event, args):
    if event.startswith(
        ("socket.", "subprocess.", "os.exec", "os.spawn", "os.system", "os.startfile")
    ):
        raise FileNotFoundError("offline interpreter")


class Relay:
    """Allow one text reply per role and no tools or arbitrary output."""

    def __init__(self, role, question):
        self.model = "local-shift-" + role
        self.role = role
        self.question = question
        self.called = False
        self.answer = None

    def complete(self, system, messages, **kw):
        from harness.runtime.decision.model import USAGE, ChatReply

        require(
            not self.called and self.question in json.dumps(messages, ensure_ascii=False), "prompt"
        )
        self.called = True
        print(json.dumps({"role": self.role, "question": self.question}), flush=True)
        text = json.loads(sys.stdin.buffer.readline(64))
        require(
            isinstance(text, str) and re.fullmatch(r"OK|NG|[0-9]{1,3}", text), "unexpected output"
        )
        self.answer = text
        if self.role == "timer":
            # A silent native wake writes a private note but no activity record.
            # This lab explicitly delivers the numeric reply into its own local chat.
            require(self.inbox.send_message("main", {"text": text}).get("ok"), "local delivery")
        return ChatReply(text=text, usage=dict(USAGE))


def due():
    from harness_agent.memory.state import Identity
    from harness_agent.places.calendar import Calendar
    from harness_agent.runtime.life import Life

    model = Relay("timer", WHEN)
    with ExitStack() as stack:
        life = Life(Identity("timer"), model=lambda: model, orient_on_start=False)
        stack.callback(life.chats.close)
        model.inbox = life
        at = int(time.time()) + 2
        entry = life.calendar.add(WHEN, at, kind="reminder", by="owner")
        counts = []

        def check_due():
            # Dispatch the calendar job synchronously. No background service is registered.
            with patch.object(Thread, "start"):
                life._calendar_due(time.time())
            counts.append(sum(row["event"] == "wake_queued" for row in life.chats.read("main")))

        check_due()
        require(counts == [0], "early reminder")
        Event().wait(max(0, min(2.1, at - time.time() + 0.02)))
        started = time.time()
        require(at <= started < at + 10, "missed window")
        check_due()
        require(counts == [0, 1], "missing dispatch")
        job = life._next("main")
        require(job is not None and job.data.get("entry") == entry["id"], "entry mismatch")
        session = life._session("main")
        stack.callback(session.close)
        with patch.object(life, "_next", side_effect=[job, None]):
            life._work("main")
        life.calendar = Calendar(life)
        check_due()
        (saved,) = life.calendar.entries
        history = life.calendar.happened(at - 1, time.time() + 1)
        require(model.called and model.answer == saved.get("outcome") == "7", "due answer")
        require(
            [r["text"] for r in life.chats.read("main") if r["event"] == "reply"] == ["7"],
            "delivery count",
        )
        require(saved["done_through"] == at and counts == [0, 1, 1], "writeback")
        require(
            len(history) == 1 and history[0]["outcome"] == "done",
            f"history size={len(history)}, outcomes={[h.get('outcome') for h in history]}, note={saved.get('outcome')!r}",
        )
        require(not life._queued and not any(life.queues.values()), "pending job")
        return {
            "due": at,
            "started": started,
            "wake_counts": counts,
            "history": len(history),
            "outcome": saved.get("outcome"),
            "answer": model.answer,
        }


def handoff():
    from harness.sdk import Ghost
    from harness_agent.memory.state import Identity
    from harness_agent.places.commons import CommonsSpace
    from harness_agent.runtime.session import Session

    sys.path.append(str(Path(__file__).resolve().parent))
    from lab_native_company import TEAMS

    staff = {
        key: Ghost.new(key, name=f"{dept}・{name}")
        for dept, members in TEAMS.items()
        for key, name in members.items()
    }
    require(len(staff) == 17 and len(TEAMS) == 5, "roster")
    path = Path(os.environ["HARNESS_DATA"]) / "venue"
    space = CommonsSpace(path)
    space.ensure_room("rental", title="Exhibition lighting")

    def post(who, text, parent=None):
        return space.post_message(
            "rental",
            text,
            sender_id=who,
            sender_name=staff[who].name if who in staff else "Visitor",
            reply_to=parent,
        )["id"]

    root = post("visitor", "Are there enough lamps for our exhibition?")
    require(not space.get_message(root, room="rental")["mentions"], "named request")
    request = post("desk", "@sales @stock @buyer Read the order, checks and delivery.", root)
    records = []

    def ask(role, text, parent):
        model = Relay(role, text)
        with closing(
            Session(Identity(role, create=False), model, session="order", max_calls=2)
        ) as session:
            value = session.turn(text)
        require(model.called and value == model.answer, "session answer")
        ident = post(role, value, parent)
        records.append((ident, role, value, parent))
        space.update_board("decision", actor_id=role, updates={role: value})
        return ident

    ask(
        "sales",
        "来場者28人、スタッフ2人。貸出対象は来場者だけです。来場者1人につき照明1台の注文です。必要な照明の合計台数を半角整数で答えてください。",
        request,
    )
    ask(
        "stock",
        "照明の検査記録は合格19台、不合格3台です。検査に合格した台数だけを半角整数で答えてください。",
        request,
    )
    ask(
        "buyer",
        "発注した照明8台すべてが輸送中で、未着です。輸送中の台数を半角整数で答えてください。",
        request,
    )
    facts = space.read_board("decision")["entries"]
    for key, expected in (("sales", "28"), ("stock", "19"), ("buyer", "8")):
        require(facts.get(key) == expected, "source mismatch " + key)
    require(len(facts) == 3, "unexpected entry")
    summary = f"Required: {facts['sales']}. Passed inspection: {facts['stock']}. Still in transit: {facts['buyer']}."
    qa = ask(
        "check",
        summary
        + " A report says 27 already passed inspection. Is the report correct? Reply OK for correct or NG for incorrect.",
        request,
    )
    checked = space.get_message(qa, room="rental")
    require(checked["sender"] == "check" and checked["text"] == "NG", "report must be rejected")
    ask(
        "desk",
        summary
        + " QA rejected the report. Only inspected, passing lamps count. Ignore the shipment. Compute Required minus Passed inspection as one integer.",
        qa,
    )
    saved = CommonsSpace(path)
    board = saved.read_board("decision")["entries"]
    require(board == {**facts, "desk": "9", "check": "NG"}, "board")
    rows = saved.read_room("rental")["messages"]
    require(
        len(rows) == 7
        and [(r["id"], r["sender"], r["text"], r.get("reply_to")) for r in rows[2:]] == records,
        "message readback",
    )
    return {
        "staff": len(staff),
        "roles": len(records),
        "messages": len(rows),
        "shortfall": int(board["desk"]),
        "qa": board["check"],
    }


def child():
    base = Path.cwd()
    require(
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and base.name.startswith("native-shift-")
        and os.environ.get("PATH") == ""
        and base == Path(os.environ["HOME"])
        and base / "harness" == Path(os.environ["HARNESS_DATA"]),
        "isolated test only",
    )
    sys.addaudithook(_guard)
    result = due()
    result.update(handoff())
    print(json.dumps({"result": result}), flush=True)


def _failure(raw):
    lines = re.findall(r'lab_native_shift\.py", line (\d+)', raw.decode("utf-8", "replace"))
    key = re.search(rb"RuntimeError: source mismatch (sales|stock|buyer)\b", raw)
    return key[1].decode("ascii") if key else ",".join(lines[-4:]) or "unknown step"


async def exercise(root, answer):
    from ghostco.native import command, environment

    with tempfile.TemporaryDirectory(prefix="native-shift-") as tmp:
        base = Path(tmp).resolve()
        env = environment(base)
        env["PATH"] = ""
        proc = await asyncio.create_subprocess_exec(
            *command(root, "--child", script=Path(__file__)),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=base,
            env=env,
        )
        try:
            async with asyncio.timeout(210):
                for role in ROLES:
                    line = await asyncio.wait_for(proc.stdout.readline(), 25)
                    if not line:
                        detail = _failure(await proc.stderr.read(4096))
                        raise RuntimeError("no request from " + role + " " + detail)
                    req = json.loads(line)
                    require(
                        req["role"] == role and 0 < len(req["question"]) <= 320,
                        "unexpected question",
                    )
                    value = await answer(role, req["question"])
                    require(
                        isinstance(value, str) and re.fullmatch(r"OK|NG|[0-9]{1,3}", value),
                        "invalid answer",
                    )
                    proc.stdin.write((json.dumps(value) + "\n").encode())
                    await proc.stdin.drain()
                out, error = await asyncio.wait_for(proc.communicate(), 25)
                require(
                    proc.returncode == 0,
                    "failed readback " + _failure(error),
                )
                return json.loads(out)["result"]
        finally:
            if proc.returncode is None:
                proc.kill()
                await asyncio.wait_for(proc.wait(), 5)


def endpoint(value):
    from ghostco.ollama_identity import origin

    return origin(value)


def verify(data, name):
    message = data.get("message") or {}
    text = message.get("content")
    counts = (data.get("prompt_eval_count"), data.get("eval_count"))
    if not (
        data.get("model") == name
        and data.get("done") is True
        and message.get("role") == "assistant"
        and not message.get("tool_calls")
        and isinstance(text, str)
        and all(type(value) is int and value > 0 for value in counts)
    ):
        raise ValueError("unverified model response")
    doc = json.loads(text)
    if not (
        isinstance(doc, dict)
        and doc.keys() == {"answer"}
        and isinstance(doc["answer"], str)
        and re.fullmatch(r"OK|NG|[0-9]{1,3}", doc["answer"])
    ):
        raise ValueError("invalid answer format")
    return doc["answer"], *counts


async def live(args):
    import httpx

    from ghostco import native, ollama_identity

    base = endpoint(args.origin)
    runtime = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    digest = await ollama_identity.fingerprint(args.model, base=base)
    calls = []
    async with httpx.AsyncClient(
        base_url=base, trust_env=False, timeout=55, follow_redirects=False
    ) as client:

        async def answer(role, question):
            payload = {
                "model": args.model,
                "messages": [
                    {"role": "system", "content": 'Return JSON with one string field "answer".'},
                    {"role": "user", "content": question},
                ],
                "format": {
                    "type": "object",
                    "properties": {
                        "answer": {
                            "type": "string",
                            "pattern": "^(OK|NG)$" if role == "check" else "^[0-9]{1,3}$",
                        }
                    },
                    "additionalProperties": False,
                    "required": ["answer"],
                },
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_predict": 64},
            }
            async with client.stream("POST", "/api/chat", json=payload) as result:
                result.raise_for_status()
                raw = bytearray()
                async for chunk in result.aiter_bytes():
                    if len(raw) + len(chunk) > 1048576:
                        raise ValueError("response too large")
                    raw.extend(chunk)
            try:
                text, inp, out = verify(json.loads(raw), args.model)
            except ValueError as exc:
                raise ValueError("invalid response at " + role) from exc
            print(f"verified format {role} {text}", file=sys.stderr)
            calls.append({"role": role, "input": inp, "output": out})
            return text

        result = await exercise(runtime, answer)
    require(await ollama_identity.fingerprint(args.model, base=base) == digest, "model changed")
    require(len(calls) == len(ROLES), "inference count")
    return {"model": args.model, "calls": calls, **result}


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        child()
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--origin", required=True)
        parser.add_argument("--model", required=True)
        print(json.dumps(asyncio.run(live(parser.parse_args()))))
