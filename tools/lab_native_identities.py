"""Offline identity round trip through the real native CLI and SDK."""

import inspect
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ghostco import native

# Install before upstream imports in both isolated interpreters. No host, even on loopback.
GUARD = """
import sys
def offline(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.system",
                         "os.startfile", "os.fork", "os.posix_spawn")):
        raise PermissionError("offline lab")
sys.addaudithook(offline)
"""
LAUNCH = """
import functools, subprocess, sys
from ghostco import native
from ghostco.cli import main
guard = sys.argv.pop(1)
native._RUN = guard + native._RUN
native._SCRIPT = guard + native._SCRIPT
subprocess.run = functools.partial(subprocess.run, timeout=15)
raise SystemExit(main())
"""


def sdk():
    import json
    import sys
    from pathlib import Path

    from harness.sdk import Agent, Ghost
    from harness_agent.memory import state

    base = Path(__file__).parent / "company/native/operator/packages/agents"
    if state.agents_root().resolve() != base:
        raise RuntimeError("unexpected SDK home")

    def rejected(call, message):
        try:
            call()
        except state.IdentityError as exc:
            if message in str(exc):
                return
        raise RuntimeError("unexpected SDK resolution")

    phase = sys.argv[1]
    if phase == "single":
        assert Ghost().id == Agent().id == "maple" and state.current() is None
        Agent.new("cedar", name="Cedar")
        rejected(Ghost, "none chosen")
        rejected(lambda: Agent.new("maple"), "exists already")
    elif phase == "selected":
        assert Agent().id == "maple"
        Ghost().rename("Leaf")
        Agent.use("cedar")
    elif phase == "deleted":
        rejected(lambda: Ghost("maple"), "no identity")
        other = Agent()
        assert other.id == "cedar" and other.folder.resolve() == base / "cedar"
        other.delete()
        rejected(lambda: Agent("cedar"), "no identity")
        assert Ghost.list() == []
        print("[]")
        return
    bot = Ghost("maple")
    assert bot.folder.resolve() == base / "maple"
    assert "Speak briefly." in (bot.folder / "SOUL.md").read_text("utf-8")
    assert "Keeper" in (bot.folder / "USER.md").read_text("utf-8")
    assert state.Identity(bot.id, create=False).avatar_preset == "ghost-mint"
    print(
        json.dumps(
            [
                [row["id"], row["name"], row["current"], Agent(row["id"]).fingerprint]
                for row in Ghost.list()
            ]
        )
    )


def require(ok, step):
    if not ok:
        raise RuntimeError(step)


def exercise():
    source = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch).resolve()
        home = tmp / "company"
        home.mkdir(mode=0o700)
        (home / "native").mkdir(mode=0o700)
        shutil.copytree(source, home / "native/runtime")
        script = tmp / "probe.py"
        script.write_text(inspect.getsource(sdk) + "\nsdk()\n", encoding="utf-8")
        env = native.environment(tmp / "desktop")
        env.update(
            GHOSTCO_HOME=str(home),
            PATH=env["TEMP"],
            PYTHONPATH=str(Path(native.__file__).resolve().parents[1]),
        )
        operator = home / "native/operator"
        agents = operator / "packages/agents"

        def run(*args, error=None):
            result = subprocess.run(
                [sys.executable, "-B", "-c", LAUNCH, GUARD, *args],
                check=False,
                cwd=tmp,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=22,
            )
            step = args[3] if args[1] == "script" else args[2] + " " + args[4]
            require(not (operator / "harness/host/host.json").exists(), "host started")
            if error:
                require(result.returncode != 0 and error.encode() in result.stderr, step)
                return
            require(result.returncode == 0, step)
            return json.loads(result.stdout)

        def cli(alias, *args, **kwargs):
            return run("native", "run", alias, "--json", *args, **kwargs)

        def probe(phase):
            return run("native", "script", str(script), phase)

        require(not operator.exists(), "nonempty lab")
        cli(
            "ghost",
            "new",
            "maple",
            "--name",
            "Maple",
            "--soul",
            "Speak briefly.",
            "--owner-name",
            "Keeper",
            "--avatar",
            "ghost-mint",
        )
        first = cli("agent", "about", "-v")
        key = first["fingerprint"]
        require(first["id"] == "maple" and not first["current"] and key, "single")
        rows = probe("single")
        require(len(rows) == 2 and rows[1] == ["maple", "Maple", False, key], "SDK list")
        other = rows[0][3]
        require(other and other != key, "distinct keys")
        cli("ghost", "about", error="none chosen")
        cli("agent", "new", "maple", error="exists already")
        cli("ghost", "use", "maple")
        cli("agent", "rename", "Sprout")
        listed = cli("ghost", "list", "-v")
        expected = [["cedar", "Cedar", False, other], ["maple", "Sprout", True, key]]
        require(
            [[r["id"], r["name"], r["current"], r["fingerprint"]] for r in listed]
            == expected
            == probe("renamed"),
            "CLI rename",
        )
        require(
            probe("selected") == [["cedar", "Cedar", True, other], ["maple", "Leaf", False, key]],
            "SDK rename",
        )
        require(cli("ghost", "about", "-v")["fingerprint"] == other, "SDK selection")
        row = cli("agent", "about", "--identity", "maple", "-v")
        require(
            row["name"] == "Leaf"
            and row["fingerprint"] == key
            and Path(row["folder"]).resolve() == agents / "maple",
            "explicit identity",
        )
        require(cli("ghost", "delete", "maple", "--yes") == {"deleted": "maple"}, "delete")
        cli("agent", "about", "--identity", "maple", error="no identity")
        require(probe("deleted") == [], "SDK delete")
        cli("ghost", "about", "--identity", "cedar", error="no identity")
        require(not any((agents / name).exists() for name in ("maple", "cedar")), "cleanup")
        return {"created": 2, "distinct_fingerprints": 2, "renamed": 2, "deleted": 2}


if __name__ == "__main__":
    print(json.dumps(exercise()))
