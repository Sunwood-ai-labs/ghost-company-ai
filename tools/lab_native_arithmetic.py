"""Offline TaskRun probe with one upstream Python kernel and two literal cells."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Event, Timer
from unittest.mock import patch

_CELLS = ("subtotal = 6 * 7\nprint(subtotal)", "print(subtotal + 5)")
_TURNS = [["answer", "42"], ["answer", "47"], ["done", None]]


def _literal(index, code):
    if index not in (0, 1) or code.strip() != _CELLS[index]:
        raise ValueError("unexpected arithmetic cell")
    return _CELLS[index]


def _child():
    base = Path.cwd()
    workspace = base / "arithmetic"
    if not (
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and base.name.startswith("native-arithmetic-")
        and all(
            os.environ.get(key) == str(base / suffix)
            for key, suffix in (
                ("HOME", ""),
                ("USERPROFILE", ""),
                ("HARNESS_HOME", "packages"),
                ("HARNESS_DATA", "harness"),
                ("TMPDIR", "tmp"),
                ("TEMP", "tmp"),
                ("TMP", "tmp"),
            )
        )
    ):
        raise ValueError("isolated arithmetic lab required")
    workspace.mkdir()
    children = []
    expired = Event()
    command = [
        sys.executable,
        "-u",
        "-m",
        "harness.runtime.execution.kernel",
        "--bootstrap",
        "harness.runtime.execution.session:create_session",
        "--options",
        "-",
    ]
    guarded = [sys.executable, "-S", "-B", "-P", *command[1:]]

    def audit(event, args):
        if event in {
            "socket.connect",
            "socket.getaddrinfo",
            "socket.bind",
            "socket.sendto",
            "os.system",
            "os.exec",
            "os.spawn",
            "os.posix_spawn",
        }:
            raise RuntimeError("unexpected network or process operation")
        if event == "subprocess.Popen":
            expected = subprocess.list2cmdline(guarded) if os.name == "nt" else guarded
            if children or args[:3] != (sys.executable, expected, str(workspace)):
                raise RuntimeError("unexpected kernel launch")

    sys.addaudithook(audit)
    from harness.config.agent import TaskConfig
    from harness.runtime.decision.model import ScriptedChat
    from harness.runtime.execution.kernel import Kernel
    from harness.runtime.execution.noenv import NoEnvironment
    from harness.runtime.task.run import TaskRun

    class LabProcess(subprocess.Popen):
        def __init__(self, args, **kwargs):
            if expired.is_set() or args != command or children or kwargs["cwd"] != str(workspace):
                raise RuntimeError("only one native kernel allowed")
            super().__init__(guarded, executable=sys.executable, **kwargs)
            children.append(self)
            if expired.is_set():
                cleanup()
                raise TimeoutError("kernel launch exceeded deadline")

    model = ScriptedChat(
        [
            f"<python>\n{_CELLS[0]}\n</python>",
            "42",
            f"<python>\n{_CELLS[1]}\n</python>",
            "47",
            "<done>quiet</done>",
        ],
        waits=False,
    )
    cfg = TaskConfig(
        path=Path("tasks.toml"),
        task="offline",
        seeds=[0],
        embodiment="none",
        system_prompt="Calculate.",
        base_prompt="Calculate.",
        main={"model": "scripted"},
        verifier={},
        environment={"endpoint": "offline"},
        max_model_calls=6,
        max_wall_seconds=8,
        runtime={
            "purpose": "optional",
            "lazy_kernel": True,
            "verifier": False,
            # Native file, network and process guards without Linux namespaces.
            "isolation": {"sandbox": False},
            "skills": [],
        },
    )
    run = TaskRun(
        cfg,
        0,
        Path("probe"),
        chat=model,
        environment=NoEnvironment(),
        interactive=True,
        instruction="Multiply six by seven.",
    )
    run.program_directory = workspace
    turns, outputs, pids = [], [], []
    start = Kernel.start

    def observed(kernel, code, *args, **kwargs):
        literal = _literal(len(outputs), code)
        if kernel.process is not children[0] or kernel.process.poll() is not None:
            raise RuntimeError("kernel changed or exited")
        reply = start(kernel, literal, *args, **kwargs)
        if reply["status"] != "ok":
            raise RuntimeError(str(reply)[:500])
        outputs.append(reply["stdout"].strip())
        pids.append(kernel.process.pid)
        return reply

    def advance(reason, result):
        turns.append([reason, result])
        if (
            len(turns) < 3
            and turns == _TURNS[: len(turns)]
            and outputs == ["42", "47"][: len(turns)]
        ):
            run.send_message(("Add five.", "Finish quietly.")[len(turns) - 1], sender="internal")
        else:
            run.close()

    def cleanup():
        for child in children[:1]:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=2)

    run.on_turn_done = advance

    def expire():
        expired.set()
        cleanup()

    deadline = Timer(14, expire)
    deadline.start()
    try:
        with (
            patch("harness.core.trace.git_revision", return_value={"commit": None, "dirty": None}),
            patch.object(subprocess, "Popen", LabProcess),
            patch.object(Kernel, "start", observed),
        ):
            summary = run.run()
        if "error" in summary or turns != _TURNS or outputs != ["42", "47"] or model.calls != 5:
            log = Path("probe/kernel.log")
            tail = log.read_text(errors="replace")[-750:] if log.exists() else ""
            raise RuntimeError(str((summary.get("error"), turns, outputs, tail)))
        (child,) = children
        if child.poll() != 0 or not child.stdin.closed or not child.stdout.closed:
            raise RuntimeError("kernel not cleanly reaped")
        return {
            "turns": turns,
            "stdout": outputs,
            "kernel_pids": pids,
            "returncode": child.returncode,
            "model_calls": model.calls,
        }
    finally:
        deadline.cancel()
        deadline.join(timeout=3)
        cleanup()


def main():
    from ghostco import native

    home = Path(os.environ.get("GHOSTCO_NATIVE_LAB_HOME", ""))
    if not home.is_absolute():
        raise ValueError("absolute GHOSTCO_NATIVE_LAB_HOME required")
    root = native.checked(home)
    with tempfile.TemporaryDirectory(prefix="native-arithmetic-") as temp:
        base = Path(temp).resolve()
        env = native.environment(base)
        env["PATH"] = str(base)
        result = subprocess.run(
            native.command(root, "--child", script=Path(__file__).resolve()),
            check=False,
            cwd=base,
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        if result.returncode:
            raise RuntimeError(result.stderr[-1800:])
        print(json.dumps(json.loads(result.stdout)))


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        print(json.dumps(_child()))
    else:
        main()
