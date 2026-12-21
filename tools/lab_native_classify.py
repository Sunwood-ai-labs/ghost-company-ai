"""GB-42: exercise native owner turns with two synthetic sentences only."""

import argparse
import asyncio
import json
import os
import sys
import tempfile
from contextlib import closing
from pathlib import Path

MODEL = "qwen3:4b-instruct-2507-q4_K_M"
QUESTIONS = (
    "私は短い箇条書きの回答が好きです。",
    "電池残量が17%を下回ったら毎回「充電」と知らせてください。",
)
MEMORY = "life__remember"
RULE = "life__reaction"
SYSTEM = (
    "Choose one native tool for the owner's request. Output JSON only. "
    'For a stable preference use {"tool":"life__remember"}. '
    'For an objective battery-triggered reminder use {"tool":"life__reaction",'
    '"below":integer,"remind":"quoted reminder"}. Extract values from the request.'
)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def arguments(doc, index):
    check(isinstance(doc, dict), "invalid decision")
    key = f"sample{index}"
    if doc == {"tool": MEMORY}:
        return {"key": key, "text": QUESTIONS[index]}
    check(
        doc.keys() == {"tool", "below", "remind"}
        and doc["tool"] == RULE
        and type(doc["below"]) is int
        and 0 < doc["below"] <= 100
        and isinstance(doc["remind"], str)
        and 0 < len(doc["remind"]) <= 16
        and doc["remind"] in QUESTIONS[index],
        "unsafe decision",
    )
    return {
        "name": key,
        "under": "dispatch",
        "when": {"fact": "battery", "below": doc["below"]},
        "do": {"remind": doc["remind"]},
    }


class Relay:
    model = "local-classify"
    uses_native_tools = True

    def __init__(self, index):
        self.index = index
        self.decision = None
        self.calls = 0

    def complete(self, system, messages, **options):
        from harness.runtime.decision.model import USAGE, ChatReply

        self.calls += 1
        if self.calls == 2 and self.decision:
            # End the native tool round without another inference.
            return ChatReply(text="end", usage=dict(USAGE))
        check(self.calls == 1, "unexpected round")
        question = QUESTIONS[self.index]
        check(question in json.dumps(messages, ensure_ascii=False), "missing owner text")
        offered = {t["function"]["name"] for t in options.get("tools") or []}
        check({MEMORY, RULE} <= offered, "missing native tools")
        print(json.dumps(question), flush=True)
        doc = json.loads(sys.stdin.buffer.readline(1024))
        args = arguments(doc, self.index)
        self.decision = doc
        call = {
            "id": "lab",
            "type": "function",
            "function": {"name": doc["tool"], "arguments": json.dumps(args, ensure_ascii=False)},
        }
        return ChatReply(text="", tool_calls=[call], usage=dict(USAGE, finish_reason="tool_calls"))


def turn(index):
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life
    from harness_agent.tree.reactions import Tree

    key = f"sample{index}"
    relay = Relay(index)
    life = Life(Identity(key), model=lambda: relay, orient_on_start=False)
    # Direct session turns bypass the queue that normally sets the sender level.
    life.levels["main"] = "owner"
    with closing(life.chats), closing(life._session("main")) as session:
        session.turn(QUESTIONS[index])
    identity = Identity(key, create=False)
    entry = identity.memory_entry(key)
    node = Tree(identity).node(key)
    doc = relay.decision
    check(doc and relay.calls == 2, "incomplete native turn")
    args = arguments(doc, index)
    if doc["tool"] == MEMORY:
        check(not node and entry and entry["text"] == QUESTIONS[index], "memory readback")
        return {"memory": entry["text"]}
    check(
        not entry
        and node
        and node["origin"]["by"] == "owner"
        and node["when"] == args["when"]
        and node["do"] == args["do"],
        "tree readback",
    )
    return {"node": {k: node[k] for k in ("name", "when", "do", "origin")}}


def child():
    base = Path.cwd()
    check(
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and base.name.startswith("native-classify-")
        and os.environ["PATH"] == ""
        and base == Path(os.environ["HOME"])
        and base / "harness" == Path(os.environ["HARNESS_DATA"]),
        "isolated child only",
    )
    sys.path.append(str(Path(__file__).resolve().parent))
    from lab_native_shift import _guard

    sys.addaudithook(_guard)
    print(json.dumps([turn(i) for i in range(len(QUESTIONS))]), flush=True)


async def exercise(root, answer):
    from ghostco.native import command, environment

    with tempfile.TemporaryDirectory(prefix="native-classify-") as tmp:
        base = Path(tmp).resolve()
        proc = await asyncio.create_subprocess_exec(
            *command(root, "--child", script=Path(__file__)),
            cwd=base,
            env=environment(base) | {"PATH": ""},
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            async with asyncio.timeout(30):
                decisions = []
                for i, question in enumerate(QUESTIONS):
                    raw = await proc.stdout.readline()
                    if not raw:
                        raise RuntimeError("classification child stopped before input")
                    check(json.loads(raw) == question, "unexpected input")
                    doc = await answer(question)
                    arguments(doc, i)
                    decisions.append(doc)
                    proc.stdin.write((json.dumps(doc) + "\n").encode())
                    await proc.stdin.drain()
                data, _ = await proc.communicate()
                check(proc.returncode == 0, "classification readback failed")
                saved = json.loads(data)
                check(len(saved) == len(QUESTIONS), "missing readback")
                return {"inputs": QUESTIONS, "decisions": decisions, "saved": saved}
        finally:
            if proc.returncode is None:
                proc.kill()
                await asyncio.wait_for(proc.wait(), 3)


def verify(data):
    msg = data.get("message") or {}
    check(
        data.get("model") == MODEL
        and data.get("done") is True
        and msg.get("role") == "assistant"
        and not msg.get("tool_calls")
        and isinstance(msg.get("content"), str)
        and all(
            type(data.get(k)) is int and data[k] > 0 for k in ("prompt_eval_count", "eval_count")
        ),
        "unverified response",
    )
    return json.loads(msg["content"])


def check_decisions(decisions):
    check(
        decisions == [{"tool": MEMORY}, {"tool": RULE, "below": 17, "remind": "充電"}],
        "incorrect preference or reaction",
    )


async def live(origin):
    import httpx

    from ghostco import native, ollama_identity

    base = ollama_identity.origin(origin)
    root = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    digest = await ollama_identity.fingerprint(MODEL, base=base)
    calls = []
    async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=30) as client:

        async def answer(question):
            check(len(calls) < len(QUESTIONS) and question == QUESTIONS[len(calls)], "call limit")
            payload = {
                "model": MODEL,
                "stream": False,
                "think": False,
                "format": "json",
                "options": {"temperature": 0, "num_predict": 96},
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": question},
                ],
            }
            async with client.stream("POST", "/api/chat", json=payload) as response:
                response.raise_for_status()
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    check(len(raw) + len(chunk) <= 65536, "oversize")
                    raw.extend(chunk)
            data = json.loads(raw)
            doc = verify(data)
            calls.append([data["prompt_eval_count"], data["eval_count"]])
            return doc

        try:
            result = await exercise(root, answer)
        finally:
            check(await ollama_identity.fingerprint(MODEL, base=base) == digest, "model changed")
    check(len(calls) == 2, "missing inference")
    check_decisions(result["decisions"])
    return {"model": MODEL, "digest": digest, "tokens": calls, **result}


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        child()
    else:
        parser = argparse.ArgumentParser(allow_abbrev=False)
        parser.add_argument("--live", action="store_true", required=True)
        parser.add_argument("--origin", default="http://127.0.0.1:11434")
        print(json.dumps(asyncio.run(live(parser.parse_args().origin)), ensure_ascii=False))
