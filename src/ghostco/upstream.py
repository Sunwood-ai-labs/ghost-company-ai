"""Trusted local CLI only. No service, model tool or DM dispatch."""

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def _identifier(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
        raise argparse.ArgumentTypeError("invalid identity ID")
    if value.upper() in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(
        r"(COM|LPT)[1-9]", value.upper()
    ):
        raise argparse.ArgumentTypeError("reserved device name")
    return value


def _name(value: str) -> str:
    if not value.strip() or not value.isprintable() or len(value) > 100 or value.startswith("-"):
        raise argparse.ArgumentTypeError("expected a printable display name (1-100 characters)")
    return value


def _arguments(argv: list[str]) -> list[str]:
    parser = argparse.ArgumentParser(
        prog="ghostco ghost",
        allow_abbrev=False,
        description="Offline Ghost Bot management. Set GHOSTCO_HARNESS_VENV first.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("list", "new", "use", "about", "card", "memory", "usage", "doctor"):
        command = commands.add_parser(action, allow_abbrev=False)
        command.add_argument("--json", action="store_true")
        if action in {"new", "use"}:
            command.add_argument("id", type=_identifier)
        elif action != "list":
            command.add_argument("--identity", type=_identifier)
        if action == "new":
            command.add_argument("--name", type=_name)
            command.add_argument(
                "--style",
                choices=("default", "professional", "friendly", "candid", "efficient", "cynical"),
            )
        if action == "usage":
            command.add_argument("--range", choices=("today", "week", "month"))
    args = vars(parser.parse_args(argv))
    # Rebuild a canonical argv. Never forward arbitrary user words to the upstream parser,
    # which treats an unknown command as a request to chat.
    words = [args.pop("command")]
    if "id" in args:
        words.append(args.pop("id"))
    for key, value in args.items():
        if value:
            words.append("--" + key)
            if value is not True:
                words.append(value)
    return words


def _offline(event, args):
    if event.startswith(
        (
            "socket.",
            "subprocess.",
            "os.exec",
            "os.spawn",
            "os.posix_spawn",
            "os.system",
            "os.startfile",
        )
    ):
        raise PermissionError("network and process launch disabled in offline Ghost Bot")


def _check_version(agent: Path) -> None:
    package = tomllib.loads((agent / "package.toml").read_text(encoding="utf-8"))["package"]
    if (
        sys.prefix == sys.base_prefix
        or version("the-harness") != "0.93.0"
        or package["name"] != "agent"
        or package["version"] != "0.7.0"
    ):
        raise ValueError("expected the-harness 0.93.0 and agent 0.7.0")


def _child(words: list[str]) -> int:
    sys.addaudithook(_offline)
    root = Path(sys.prefix)
    if not sys.flags.isolated or Path.cwd() != root / "ghostco-home":
        raise ValueError("use ghostco ghost from the main environment")
    agent = root / "agent"
    _check_version(agent)
    sys.path.insert(0, str(agent))
    from harness_agent import cli

    if words[0] == "usage":
        return cli.usage(words[1:])
    if words[0] == "card":
        from harness_agent.identity.take import share_card

        identity = cli.open_identity(words[-1] if "--identity" in words else None)
        # With no consent callback the upstream API returns a preview without writing.
        card = share_card(identity, "preview.json")
        print(json.dumps({"identity": identity.id, "texts": card["texts"]}, ensure_ascii=False))
        return 0
    if words[0] == "new":
        words.extend(["--proactive", "off"])
    return cli.main(words)


def main(argv: list[str]) -> int:
    try:
        words = _arguments(argv or ["--help"])
    except SystemExit as exc:
        return int(exc.code)
    try:
        root = Path(os.environ.get("GHOSTCO_HARNESS_VENV", ""))
        if not root.is_absolute():
            raise ValueError("set GHOSTCO_HARNESS_VENV to an absolute dedicated venv path")
        root = root.resolve(strict=True)
        if root in {Path(sys.prefix).resolve(), Path.home().resolve()}:
            raise ValueError("use a separate dedicated venv")
        if os.pathsep in str(root):
            raise ValueError("invalid package search path")
        python = root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not all(
            p.is_file()
            for p in (
                python,
                root / "pyvenv.cfg",
                root / "agent/package.toml",
                root / "agent/settings.toml",
                root / "agent/harness_agent/cli.py",
            )
        ):
            raise ValueError("incomplete Ghost Bot venv (see docs/upstream.md)")
        config = (root / "pyvenv.cfg").read_text(encoding="utf-8")
        if not re.search(r"(?im)^include-system-site-packages\s*=\s*false\s*$", config):
            raise ValueError("system site packages must be disabled")
        home = root / "ghostco-home"
        if home.resolve() != home:
            raise ValueError("linked Ghost Bot home")
        home.mkdir(mode=0o700, exist_ok=True)
        for folder in (home / "install", home / "data"):
            if folder.resolve() != folder:
                raise ValueError("linked Ghost Bot state")
        env = {
            key: str(home)
            for key in (
                "HOME",
                "USERPROFILE",
                "APPDATA",
                "LOCALAPPDATA",
                "TEMP",
                "TMP",
                "TMPDIR",
                "XDG_CONFIG_HOME",
                "XDG_CACHE_HOME",
                "XDG_DATA_HOME",
            )
        }
        env.update(
            HARNESS_PACKAGE_ROOTS=str(root / "agent"),
            HARNESS_HOME=str(home / "install"),
            HARNESS_DATA=str(home / "data"),
        )
        if os.name == "nt":
            env["SystemRoot"] = os.environ["SystemRoot"]
        result = subprocess.run(
            [str(python), "-I", "-X", "utf8", str(Path(__file__).resolve()), *words],
            check=False,
            shell=False,
            env=env,
            cwd=home,
            stdin=subprocess.DEVNULL,
            timeout=30,
        )
        return result.returncode
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"ghostco ghost: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    try:
        raise SystemExit(_child(_arguments(sys.argv[1:])))
    except (OSError, ValueError, ImportError, KeyError, PackageNotFoundError) as error:
        print(f"ghostco ghost: {error}", file=sys.stderr)
        raise SystemExit(2)
