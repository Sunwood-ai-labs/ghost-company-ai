"""Opt-in inspections with a fixed control or a live, local handoff in a temporary home."""

import io
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import chdir, closing, redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def table_for(threshold):
    from ghostco import native_capacity as capacity

    gib = 2**30
    fixtures = {
        "private-volume-a": SimpleNamespace(total=100 * gib, free=19 * gib),
        "private-volume-b": SimpleNamespace(total=50 * gib, free=10 * gib),
    }
    with (
        patch.object(capacity, "_volume", side_effect=lambda name: (name, name)),
        patch.object(capacity.shutil, "disk_usage", side_effect=fixtures.__getitem__),
    ):
        data = capacity._report(list(fixtures), threshold)
    require([v["warning"] for v in data["volumes"]] == [True, False], "threshold control")
    table = capacity._markdown(data)
    require("private-volume" not in table, "input label leaked")
    return table


def dispatch(folder, threshold):
    from harness_agent.places.commons import CommonsSpace

    table = table_for(threshold)
    summary = table.splitlines()[-1]
    report = f"容量点検　{summary}。詳細は inspection.md をご覧ください。"
    sender = {"sender_id": "inspector", "sender_name": "点検担当"}
    with closing(CommonsSpace(folder)) as space:
        space.ensure_room("ops", title="点検")
        space.write_file("inspection.md", table, **sender)
        key = space.post_message("ops", report, **sender)["id"]

    receipt = "点検表を受け取りました。"
    with closing(CommonsSpace(folder)) as space:
        saved = space.read_file("inspection.md")["content"]
        require(saved == table, "table readback")
        pending = space.read_room("ops")["messages"]
        require([(m["id"], m["text"]) for m in pending] == [(key, report)], "pending")
        space.post_message("ops", receipt, sender_id="desk", sender_name="受付", reply_to=key)

    with closing(CommonsSpace(folder)) as space:
        rows = space.read_room("ops")["messages"]
        require(
            [(m["sender"], m["text"], m.get("reply_to")) for m in rows]
            == [("inspector", report, None), ("desk", receipt, key)],
            "receipt readback",
        )
        require("amberquartz" not in str(rows) + saved and "|" not in report, "privacy")
        return {
            "table": saved,
            "messages": len(rows),
            "pending": len(pending),
            "received": len(rows) - len(pending),
        }


def handoff():
    """Take one live reading after a foreground deadline. Only publish a checked receipt."""
    from harness_agent.memory.state import Identity
    from harness_agent.places.calendar import Calendar
    from harness_agent.places.chats import Chats
    from harness_agent.places.commons import CommonsSpace

    from ghostco import capacity_check, native_capacity

    owner = Identity("inspector")
    with closing(Chats(owner)) as chats:
        context = SimpleNamespace(identity=owner, chats=chats, clock=time.time)
        at = int(time.time()) + 2
        key = Calendar(context).add("capacity", at)["id"]
        early = Calendar(context).due(time.time())
        require(not early, "premature dispatch")
        time.sleep(min(2.1, max(0, at - time.time() + 0.02)))
        due = Calendar(context).due(time.time())
        require([r["id"] for r in due] == [key], "expected one live occurrence")

        filename = "inspection.md"
        report = Path(filename)
        with redirect_stdout(io.StringIO()) as out:
            args = [".", ".", "--min-free-percent", "20", "--report", filename, "--json"]
            require(native_capacity.main(args) == 0, "measurement")
        packet = out.getvalue().encode()
        data = json.loads(packet)
        rows = data["volumes"]
        require([v["inputs"] for v in rows] == [[1, 2]], "volume grouping")
        count = int(rows[0]["free_bytes"] * 5 < rows[0]["total_bytes"])

        folder = Path(os.environ["HARNESS_DATA"]) / "commons"
        sender = {"sender_id": "inspector", "sender_name": "Inspector"}
        with closing(CommonsSpace(folder)) as space:
            space.ensure_room("ops", title="Inspection")
            space.write_file(filename, report.read_bytes().decode(), **sender)
            root = space.post_message("ops", filename, **sender)["id"]

        desk = Path("recipient")
        desk.mkdir()
        results, receipts = [], []
        # Only the Markdown travels through the room. Supply the trusted bytes separately.
        with chdir(desk):
            for claim, damage, expected in [
                (count + 1, False, 1),
                (count, True, 2),
                (count, False, 0),
            ]:
                with closing(CommonsSpace(folder)) as space:
                    content = space.read_file(filename)["content"].encode()
                    report.write_bytes(b" " + content[1:] if damage else content)
                    with (
                        patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(packet))),
                        redirect_stdout(io.StringIO()) as out,
                        redirect_stderr(io.StringIO()),
                    ):
                        code = capacity_check.main([filename, "--warnings", str(claim), "--json"])
                    results.append(code)
                    require(code == expected, "unexpected outcome")
                    if code == 0:
                        require(json.loads(out.getvalue())["match"], "false acceptance")
                        space.post_message(
                            "ops",
                            f"Verified {claim}",
                            sender_id="desk",
                            sender_name="Desk",
                            reply_to=root,
                        )
                with closing(CommonsSpace(folder)) as after:
                    messages = after.read_room("ops")["messages"]
                    require(messages[0]["id"] == root, "different inspection")
                    receipts.append(len(messages) - 1)
            require(receipts == [0, 0, 1], "receipt before correction")
            reply = messages[-1]
            require(
                (reply["sender"], reply["text"], reply["reply_to"])
                == ("desk", f"Verified {count}", root),
                "receipt readback",
            )
        duplicates = Calendar(context).due(time.time())
        require(not duplicates, "duplicate occurrence")
    return {
        "early": len(early),
        "due": len(due),
        "duplicates": len(duplicates),
        "inputs": len(rows[0]["inputs"]),
        "volumes": len(rows),
        "results": results,
        "receipts": receipts,
    }


def check_paths():
    # Windows can return the 8.3 TEMP alias as cwd while the homes use long names.
    root = Path.cwd().resolve(strict=True)
    homes = {"HOME": "", "USERPROFILE": "", "HARNESS_HOME": "packages", "HARNESS_DATA": "harness"}
    for key, name in homes.items():
        path = Path(os.environ[key])
        require(path.is_absolute() and path.resolve(strict=True) == root / name, "lab required")


def child():
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "isolation")
    require(not os.environ["PATH"], "empty PATH required")
    check_paths()

    def audit(event, args):
        if event.startswith("socket.") or event in {
            "subprocess.Popen",
            "os.system",
            "os.exec",
            "os.spawn",
            "os.posix_spawn",
        }:
            raise RuntimeError("external operation blocked")

    sys.addaudithook(audit)
    sys.path.append(str(Path(__file__).resolve().parents[1] / "src"))
    if sys.argv[1:] == ["--handoff"]:
        return handoff()

    from harness_agent.memory.state import Identity
    from harness_agent.places.calendar import Calendar
    from harness_agent.places.chats import Chats

    Identity("inspector").remember(
        "limit", "amberquartz 20", source="owner", scope="private", visibility="private"
    )
    owner = Identity("inspector", create=False)
    other = Identity("desk")
    hits = other.recall("amberquartz", chat="main")
    require(not hits, "other identity leak")
    require(not owner.recall("amberquartz", chat="main", private=False), "shared leak")

    at = 1800000000
    now = at - 60
    with closing(Chats(owner)) as chats:
        context = SimpleNamespace(identity=owner, chats=chats, clock=lambda: now)
        key = Calendar(context).add("容量点検", at, repeat="daily")["id"]
        now = at - 1
        early = Calendar(context).due(now)
        require(not early, "early dispatch")
        now = at
        due = Calendar(context).due(now)
        require([(r["id"], r["due_at"]) for r in due] == [(key, at)], "due")
        note = owner.memory_entry("limit")["text"]
        require(note == "amberquartz 20", "private threshold readback")
        result = dispatch(Path(os.environ["HARNESS_DATA"]) / "commons", int(note.split()[1]))
        calendar = Calendar(context)
        duplicates = calendar.due(now)
        require(not duplicates, "duplicate")
        upcoming = calendar.peek_due(at + 86400)
        require([r["id"] for r in upcoming] == [key], "daily repeat")
        calendar.remove(key)
        now = at + 86400
        cancelled = Calendar(context).due(now)
        require(not cancelled, "cancelled occurrence")
    return {
        **result,
        "other_hits": len(hits),
        "before": len(early),
        "due": len(due),
        "duplicates": len(duplicates),
        "next": len(upcoming),
        "after_cancel": len(cancelled),
    }


def exercise(*, handoff=False):
    from ghostco.native import checked, command, environment

    root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    with tempfile.TemporaryDirectory(prefix="native-inspection-") as temp:
        env = environment(Path(temp))
        env["PATH"] = ""
        run = subprocess.run(
            command(root, "--handoff" if handoff else "--child", script=Path(__file__)),
            check=False,
            cwd=temp,
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        if run.returncode:
            raise RuntimeError(run.stderr[-1000:])
    return json.loads(run.stdout)


if __name__ == "__main__":
    if sys.argv[1:] in (["--child"], ["--handoff"]):
        print(json.dumps(child()))
    elif sys.argv[1:] in ([], ["handoff"]):
        print(json.dumps(exercise(handoff=bool(sys.argv[1:]))))
    else:
        raise SystemExit("usage: python -m tools.lab_native_inspection [handoff]")
