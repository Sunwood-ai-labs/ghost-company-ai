"""Exercise native task control with a fixed, in-process arithmetic kernel double."""

import io
import json
import os
from contextlib import ExitStack
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch

_FIRST = "subtotal = 6 * 7\nprint('subtotal=', subtotal, sep='')"
_SECOND = "print('total=', subtotal + 5, sep='')"
_NOTE = "Add five before reporting."


def _check(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def exercise():
    for key in ("HOME", "USERPROFILE", "HARNESS_DATA", "HARNESS_HOME"):
        path = Path(os.environ.get(key, ""))
        if not path.is_absolute() or not path.resolve().is_relative_to(Path.cwd()):
            raise ValueError("disposable native lab required")

    from harness.config.agent import TaskConfig
    from harness.runtime.decision.model import ScriptedChat
    from harness.runtime.execution.noenv import NoEnvironment
    from harness.runtime.task.run import TaskRun
    from harness_agent.memory.state import Identity
    from harness_agent.runtime.life import Life

    class Model(ScriptedChat):
        def complete(self, system, messages, **options):
            seen = json.dumps(messages)
            if self.calls == 1:
                _check("subtotal=42" in seen and _NOTE in seen, "missing output or steer")
            if self.calls == 2:
                _check("total=47" in seen, "missing second output")
            return super().complete(system, messages, **options)

    model = Model(
        [f"<python>\n{cell}\n</python>" for cell in (_FIRST, _SECOND)]
        + ["Total 47", "<done>quiet</done>"],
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
        runtime={
            "purpose": "optional",
            "lazy_kernel": True,
            "verifier": False,
            "isolation": False,
            "skills": [],
        },
        environment={"endpoint": "offline"},
        max_model_calls=5,
        max_wall_seconds=8,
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
    turns, output, receipts = [], [], []
    namespace = {"__builtins__": {}}

    def next_turn(reason, result):
        turns.append([reason, result])
        if turns == [["answer", "Total 47"]]:
            run.send_message("No report needed.", sender="internal")
        else:
            run.close()

    run.on_turn_done = next_turn
    with ExitStack() as stack:
        with patch.object(Thread, "start"):
            life = Life(Identity("tasks"), model=lambda: model, orient_on_start=False)
            stack.callback(life.chats.close)
            session = life._session("main")
            stack.callback(session.close)
        life.busy.add("main")

        def start(code, grace, *, announce, **options):
            cell = len(output) + 1
            expected = (_FIRST, _SECOND)[cell - 1]
            _check(code.strip() == expected, "unexpected program")
            announce(cell)
            stream = io.StringIO()

            def emit(*args, **kwargs):
                if cell == 1:
                    receipts.append(life.steer("main", _NOTE))
                print(*args, file=stream, **kwargs)

            namespace["print"] = emit
            # Only the two literal fixtures above can execute, never incoming text.
            exec(expected, namespace)  # noqa: S102 - fixed literals only
            output.append(stream.getvalue().strip())
            return {"status": "ok", "cell": cell, "stdout": stream.getvalue()}

        kernel = Mock()
        kernel.start.side_effect = start
        kernel.process.poll.return_value = None
        kernel.run.return_value = {"status": "ok"}
        with (
            patch("harness.core.trace.git_revision", return_value={"commit": None, "dirty": None}),
            patch.object(session, "_in_turn", True),
            patch.object(session, "_task_run", run),
            patch("harness.runtime.task.run.Kernel", return_value=kernel),
        ):
            summary = run.run()
        _check("error" not in summary, str(summary.get("error")))
        _check(turns == [["answer", "Total 47"], ["done", None]], str(turns))
        _check(receipts == [{"steered": True, "chat": "main"}], str(receipts))
        _check(output == ["subtotal=42", "total=47"] and model.calls == 4, str(output))
        life.busy.remove("main")
        with patch.object(Thread, "start") as launch:
            worker = life.spawn_worker(
                "main", title="Offline check", mode="plan", prompt="Check 47"
            )
        _check(worker.get("ok"), str(worker))
        meta = life.chats.meta(worker["chat"])
        (job,) = life.queues[worker["chat"]]
        _check(
            job.kind == "delegated"
            and job.id == meta["delegated_job_id"]
            and job.data["worker_id"] == worker["worker_id"]
            and job.data["from_chat"] == "main"
            and job.data["text"] == "Check 47"
            and meta["mode"] == "plan"
            and launch.called,
            "worker dispatch",
        )
        _check(meta["worker_id"] == worker["worker_id"] and meta["parent_chat"] == "main", meta)
        return {
            "model": "ScriptedChat with input checks",
            "kernel": "in-process fixed arithmetic double",
            "session": "active TaskRun bound by fixture",
            "model_calls": model.calls,
            "stdout": output,
            "steered": receipts[0]["steered"],
            "turns": turns,
            "worker_parent": meta["parent_chat"],
            "worker_job": job.kind,
            "worker_mode": meta["mode"],
            "worker_started": False,
            "worker_launch_requests": launch.call_count,
        }
