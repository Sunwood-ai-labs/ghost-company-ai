"""Run real upstream libraries in disposable homes. No external user accounts required."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

CASES = (
    "memory",
    "learning",
    "commons",
    "routing",
    "board",
    "transfer",
    "rights",
    "acp",
    "queue",
    "company",
    "correction",
    "due",
    "social",
    "controls",
    "tree",
    "reflection",
    "chats",
    "skills",
    "persona",
    "tasks",
    "delegate",
    "triggers",
    "channels",
    "terminal",
    "spending",
    "recovery",
    "onboarding",
)


def child(name: str):
    if name not in CASES or not (
        sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    ):
        raise ValueError("use python -m tools.lab_native")
    base = Path.cwd()
    if any(
        not Path(os.environ[key]).resolve().is_relative_to(base)
        for key in ("HOME", "HARNESS_HOME", "HARNESS_DATA")
    ):
        raise ValueError("disposable home required")

    def audit(event, args):
        if event in {
            "socket.connect",
            "socket.getaddrinfo",
            "socket.bind",
            "os.system",
            "os.exec",
            "os.spawn",
        }:
            raise RuntimeError("unexpected network access or command")
        if event == "subprocess.Popen":
            cmd = args[1]
            expected = [sys.executable, "-E", "-s", "check.py"]
            if name == "acp":
                from lab_native_acp import _PEER

                expected = [sys.executable, "-I", "-S", "-B", "-u", "-c", _PEER]
            expected_cmd = subprocess.list2cmdline(expected) if os.name == "nt" else expected
            if (
                name not in {"transfer", "acp", "correction"}
                or cmd != expected_cmd
                or not Path(args[2]).resolve().is_relative_to(base)
            ):
                raise RuntimeError("unexpected child")

    sys.addaudithook(audit)
    sys.path.append(str(Path(__file__).resolve().parent))
    from importlib import import_module

    return import_module("lab_native_" + name).exercise()


def library(root: Path, name: str):
    from ghostco.native import command, environment

    if name not in CASES:
        raise ValueError(name)
    with tempfile.TemporaryDirectory(prefix="native-" + name + "-") as temp:
        env = environment(Path(temp))
        # Do not let optional git, browsers or external agent clients start in a fixture.
        env["PATH"] = "" if name == "company" else env["TEMP"]
        run = subprocess.run(
            command(root, "--child", name, script=Path(__file__)),
            cwd=temp,
            check=False,
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=45,
        )
        if run.returncode:
            raise RuntimeError(f"{name}: {run.stderr[-1300:]}")
        return json.loads(run.stdout)


def main():
    from ghostco.config import home_dir
    from ghostco.native import checked

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case", choices=(*CASES, "all"), nargs="?", default="all")
    selected = cli.parse_args().case
    root = checked(home_dir(create=False))
    failures = []
    for name in CASES if selected == "all" else [selected]:
        try:
            result = library(root, name)
            print(json.dumps({name: result}, ensure_ascii=True), flush=True)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            print(error, file=sys.stderr)
            failures.append(name)
    return bool(failures)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        print(json.dumps(child(sys.argv[2])))
    else:
        raise SystemExit(main())
