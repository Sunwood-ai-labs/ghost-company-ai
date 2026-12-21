"""Drive the native Chat and identity picker through prompt_toolkit, offline."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


class FixtureHost:
    def __init__(self):
        self.reads = []

    def get(self, path):
        self.reads.append(path)
        return {
            "/api/app/settings": {"values": {"general": {"language": "en"}}},
            "/api/agent/identities": [{"id": "linden", "name": "Garden sample", "current": True}],
            "/api/agent/state?identity=linden": {},
        }[path]


async def _drive():
    from harness.tui.chat import Chat
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.data_structures import Size
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    class Capture(DummyOutput):
        screen = None

        def get_size(self):
            return Size(rows=16, columns=120)

        def enter_alternate_screen(self):
            self.screen = ""

        def write(self, data):
            if self.screen is not None:
                self.screen += data

        def quit_alternate_screen(self):
            self.screen = None

    host = FixtureHost()
    output = Capture()
    results = {}
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=output) as session:
        chat = Chat(host=host, input=pipe, output=output)
        # Run the actual key bindings without _begin's session startup and watchers.
        task = asyncio.create_task(chat.app.run_async(set_exception_handler=False))

        async def until(condition, stage):
            for _ in range(200):
                if task.done():
                    await task
                    raise AssertionError("chat exited during " + stage)
                if condition():
                    return
                await asyncio.sleep(0.01)
            raise AssertionError(f"{stage}: {host.reads!r}, {output.screen!r}")

        try:
            await until(lambda: chat.app.render_counter > 0, "initial render")
            for command in ("/ghost", "/agent"):
                host.reads.clear()
                pipe.send_text(command)
                await until(lambda command=command: chat.buffer.text == command, command)
                pipe.send_text("\r")
                await until(
                    lambda: (
                        output.screen is not None
                        and all(
                            part in output.screen
                            for part in ("Ghost Bots", "linden", "Garden sample")
                        )
                    ),
                    command + " picker",
                )
                screen = output.screen
                before = chat.app.render_counter
                pipe.send_text("\x1b")
                # Win32PipeInput buffers a lone Escape as a possible VT sequence.
                if sys.platform == "win32":
                    pipe.vt100_parser.flush()
                    pipe.send_text("")
                await until(
                    lambda before=before: (
                        output.screen is None and chat.app.render_counter > before
                    ),
                    command + " return",
                )
                if chat.identity is not None or chat.buffer.text:
                    raise AssertionError("cancel changed identity or left input")
                results[command] = {"screen": screen, "reads": host.reads.copy()}
        finally:
            # Close an unfinished overlay first. Otherwise run_async waits for its
            # terminal callback and a teardown timeout masks the original failure.
            current = session.app
            if current is not None and current is not chat.app and not current.is_done:
                current.exit(result=None)
            chat.stop.set()
            if chat.app.is_running and not task.done():
                chat.app.exit()
            await asyncio.wait_for(task, 2)
    return results


def _guard(event, args):
    if event in {
        "socket.connect",
        "socket.bind",
        "socket.getaddrinfo",
        "subprocess.Popen",
        "os.system",
        "os.spawn",
        "os.exec",
        "os.startfile",
    }:
        raise RuntimeError("offline TUI lab: " + event)


def child():
    base = Path.cwd()
    expected = {
        "HOME": base,
        "USERPROFILE": base,
        "HARNESS_HOME": base / "packages",
        "HARNESS_DATA": base / "harness",
    }
    if not base.name.startswith("native-tui-") or any(
        not os.environ.get(key) or Path(os.environ[key]).resolve() != path
        for key, path in expected.items()
    ):
        raise ValueError("disposable home required")
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise ValueError("isolated interpreter required")
    import runpy

    adapter = Path(__file__).resolve().parents[1] / "src" / "ghostco" / "native_terminal.py"
    # Windows asyncio creates its internal socketpair when initializing the loop.
    with asyncio.Runner() as runner:
        sys.addaudithook(_guard)
        runpy.run_path(str(adapter))["install"]()
        return runner.run(_drive())


def exercise():
    from ghostco.native import checked, command, environment

    root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    with tempfile.TemporaryDirectory(prefix="native-tui-") as temp:
        env = environment(Path(temp))
        env["PATH"] = env["TEMP"]
        run = subprocess.run(
            command(root, "--child", script=Path(__file__)),
            check=False,
            cwd=temp,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        if run.returncode:
            raise RuntimeError(run.stderr[-1800:])
        return json.loads(run.stdout)


if __name__ == "__main__":
    print(json.dumps(child() if sys.argv[1:] == ["--child"] else exercise()))
