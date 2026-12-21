"""Audit the 0.93.0 agent CLI grammar without dispatching any command.

Run python -B -m tools.lab_native_commands PATH_TO_TRUSTED_CHECKOUT.
Only named subcommands and action choices are counted, not default invocations,
free text, option values or arguments such as the Commons policy value.
"""

import argparse
import csv
import importlib
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

TABLE = Path("docs/comparison/ghost-commands.csv")
ACTION_CHOICES = {
    "ghost chats": "action",
    "ghost queue": "action",
    "ghost import": "kind",
    "channels pair": "what",
}


def read_names(table):
    with table.open(encoding="utf-8-sig", newline="") as stream:
        names = [row["name"] for row in csv.DictReader(stream)]
    if any(not name or name != " ".join(name.split()) for name in names):
        raise ValueError("Invalid command name")
    return names


def compare(names, verified):
    counts = Counter(names)
    rows = set(counts)
    aliases = {name for name in rows if name.startswith("agent ")}
    operations = rows - aliases
    return {
        "rows": len(names),
        "operations": len(operations),
        "aliases": len(aliases),
        "verified_rows": len(rows & verified),
        "duplicates": sorted(name for name in rows if counts[name] > 1),
        "missing_from_csv": sorted(verified - rows),
        "unverified": sorted(rows - verified),
        "orphan_aliases": sorted(a for a in aliases if "ghost " + a[6:] not in operations),
    }


class ParserCaptured(BaseException):
    """Abort even through an upstream except Exception block."""


def capture(entry, words):
    def stop(parser, *args, **kwargs):
        raise ParserCaptured(parser, args[0])

    # parse_args also calls parse_known_args. Channels uses the latter directly.
    with patch.object(argparse.ArgumentParser, "parse_known_args", stop):
        try:
            entry(words)
        except ParserCaptured as caught:
            return caught.args
    raise RuntimeError("Entry did not reach argparse")


def check_help(root, target, words):
    output = StringIO()
    with (
        redirect_stdout(output),
        patch.object(target, "print_help", wraps=target.print_help) as hit,
    ):
        try:
            root.parse_args([*words, "--help"])
        except SystemExit as exc:
            if exc.code == 0 and hit.call_count == 1 and output.getvalue().strip():
                return
    raise ValueError(f"Did not reach exact help for {words}")


def probe(group, parser):
    """Return only branches actually reached via help or a parsed namespace."""
    subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if not subs:
        if group != "usage":
            raise ValueError(f"No subparser for {group}")
        check_help(parser, parser, [])
        return {group: "help"}
    (sub,) = subs
    result = {}
    for word, child in sub.choices.items():
        name = f"{group} {word}"
        check_help(parser, child, [word])
        result[name] = "help"
        key = "ghost " + word if group == "agent" else name
        if key not in ACTION_CHOICES:
            continue
        dest = ACTION_CHOICES[key]
        (action,) = [a for a in child._actions if a.dest == dest and not a.option_strings]
        for choice in action.choices:
            args = vars(parser.parse_args([word, choice]))
            if args[sub.dest] != word or args[dest] != choice:
                raise ValueError(f"Wrong branch for {name} {choice}")
            result[f"{name} {choice}"] = "choice"
    return result


def inspect_source(source):
    agent = source / "packages/agent"
    manifest = tomllib.loads((agent / "package.toml").read_text(encoding="utf-8"))
    sys.path[:0] = [str(source / "src"), str(agent), str(source / "packages/app")]
    import harness
    from harness.cli import AGENT_LIBRARY

    package = manifest["package"]
    if (harness.__version__, package["name"], package["version"]) != ("0.93.0", "agent", "0.7.0"):
        raise ValueError("Expected The Harness 0.93.0 and agent 0.7.0")
    if Path(harness.__file__).resolve() != source / "src/harness/__init__.py":
        raise ValueError("Unexpected core import")
    entries = dict(manifest["provides"]["commands"])
    # Core dispatches these four through host.library_command. Never import the host.
    entries["library"] = "harness_agent.frontends:library_main"
    branches = {}
    redirects = {}
    for group, spec in entries.items():
        module, attr = spec.split(":")
        if module not in {"harness_agent.cli", "harness_agent.frontends"}:
            raise ValueError(spec)
        loaded = importlib.import_module(module)
        if not Path(loaded.__file__).resolve().is_relative_to(agent):
            raise ValueError("Unexpected agent import")
        entry = getattr(loaded, attr)
        parser, _ = capture(entry, ["--help"])
        if group in ("ghost", "agent"):
            with redirect_stderr(StringIO()):
                status_parser, words = capture(entry, ["status"])
            args = status_parser.parse_args(words)
            if args.command == "say" and args.text == "status":
                redirects[f"{group} status"] = f"{group} say status"
            elif args.command != "status":
                raise ValueError(f"Unexpected status dispatch in {group}")
        if parser.prog != f"the-harness {group}":
            raise ValueError(parser.prog)
        found = probe(group, parser)
        if group == "library" and set(found) != {f"library {w}" for w in AGENT_LIBRARY}:
            raise ValueError("Core library routes differ from agent")
        branches.update(found)
    return branches, redirects


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--csv", type=Path, default=Path(__file__).resolve().parents[1] / TABLE)
    args = cli.parse_args()
    source = args.source.resolve(strict=True)
    names = read_names(args.csv)
    with tempfile.TemporaryDirectory(prefix="agent-grammar-") as tmp:
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
        for key in (
            "HOME",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
            "TEMP",
            "TMP",
            "HARNESS_HOME",
            "HARNESS_DATA",
            "XDG_CONFIG_HOME",
            "XDG_CACHE_HOME",
        ):
            env[key] = tmp
        run = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--worker", str(source)],
            check=False,
            cwd=tmp,
            env=env,
            capture_output=True,
            timeout=20,
        )
        if run.returncode:
            sys.stderr.buffer.write(run.stderr)
            return 1
        branches, redirects = json.loads(run.stdout)
    report = compare(names, set(branches))
    report["verified_aliases"] = sum(
        name.startswith("agent ") for name in branches if name in names
    )
    report["verified_operations"] = report["verified_rows"] - report["verified_aliases"]
    report["legacy_text_redirects"] = redirects
    report["methods"] = dict(Counter(branches.values()))
    report["branches"] = branches
    print(json.dumps(report, indent=2, sort_keys=True))
    # Success means the pinned grammar and documented discrepancies were reproduced.
    # The v0.93.0 release tag and the later comparison commit share a version.
    return int(not matches_release(report))


def matches_release(report):
    return (report["verified_operations"], report["verified_aliases"], report["unverified"]) in (
        (92, 38, ["agent status", "ghost status"]),
        (93, 39, []),
    ) and not any(report[k] for k in ("duplicates", "missing_from_csv", "orphan_aliases"))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"] and sys.flags.isolated and sys.dont_write_bytecode:

        def guard(event, args):
            if event.startswith(("socket.", "subprocess.", "os.system", "os.spawn", "os.exec")):
                raise PermissionError(event)

        sys.addaudithook(guard)
        print(json.dumps(inspect_source(Path(sys.argv[2]))))
    else:
        raise SystemExit(main())
