"""One bounded burst against a disposable native console, then idle exit and restart."""

from __future__ import annotations

import asyncio
import json
import os
import runpy
import socket
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

IDLE = 10
CLIENTS = 12
REFUSED = 42


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def child(mode, control, port):
    home = Path.cwd()
    require(
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and home.name.startswith("ghost-idle-")
        and Path(os.environ["HOME"]) == home
        and Path(os.environ["HARNESS_DATA"]) == home / "harness",
        "isolated home required",
    )
    guard = runpy.run_path(str(Path(__file__).with_name("lab_native_host.py")))["guard"]

    def offline(event, args):
        guard(event, args)
        if event == "socket.connect" and (not port or args[1][1] != port):
            # Windows asyncio builds its wakeup pair with a temporary TCP listener.
            caller = sys._getframe(1)
            if (
                os.name == "nt"
                and caller.f_code is getattr(socket.socketpair, "__code__", None)
                and caller.f_locals["lsock"].getsockname() == args[1]
            ):
                return
            raise OSError("unexpected destination")

    sys.addaudithook(offline)
    from harness import onboarding
    from harness.host.server import HostServer
    from harness_agent.memory import state

    activate = HostServer.server_activate

    def observe(server):
        # Record the backlog configured at socket activation without
        # patching listen() or touching unrelated event loop sockets.
        backlog = server.request_queue_size
        result = activate(server)
        with (home / f"backlog-{mode}").open("x", encoding="ascii") as out:
            out.write(str(backlog))
        return result

    HostServer.server_activate = observe

    def forbidden(*args, **kwargs):
        (home / "attempt").touch()
        raise RuntimeError("agent setup forbidden")

    onboarding.prepare_agent = forbidden
    if mode == "first":
        state.create("linden", display="Idle Linden", settings={"agent.proactive": "off"})
        state.use("linden")
        (home / "harness" / "models.json").write_text("[]", encoding="utf8")
    try:
        return runpy.run_path(control)["main"]("serve", IDLE)
    except ValueError as exc:
        if mode == "duplicate" and str(exc) == "host already running":
            return REFUSED
        raise


@asynccontextmanager
async def launch(root, folder, mode, port=0):
    from ghostco import native

    env = native.environment(folder)
    env.update(PATH=env["TEMP"], NO_PROXY="*")
    control = Path(native.__file__).with_name("native_console.py")
    proc = await asyncio.create_subprocess_exec(
        *native.command(root, "--child", mode, str(control), str(port), script=Path(__file__)),
        cwd=folder,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        **({"creationflags": 0x08000000} if os.name == "nt" else {}),
    )
    try:
        yield proc
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await asyncio.wait_for(proc.wait(), 5)


@asynccontextmanager
async def console(root, folder, mode):
    import httpx

    from ghostco.native_console import _address

    path = folder / "harness" / "host" / "host.json"
    require(not path.exists(), "stale address")
    async with launch(root, folder, mode) as proc:
        head = await asyncio.wait_for(proc.stdout.readline(), 12)
        require(head, "console startup failed")
        announced = json.loads(head)
        row = _address(path)
        require(
            row and row["pid"] == announced["pid"] == proc.pid and row["url"] == announced["host"],
            "unexpected listener",
        )
        async with httpx.AsyncClient(
            base_url=row["url"],
            trust_env=False,
            timeout=9,
            follow_redirects=False,
            limits=httpx.Limits(max_keepalive_connections=0),
        ) as api:
            require((await api.get("/api/host")).status_code == 401, "missing authentication")
            api.headers["X-Session-API-Key"] = row["token"]
            meta = (await api.get("/api/host")).json()
            require(
                meta["pid"] == proc.pid
                and meta["idle_limit"] == IDLE
                and meta["url"] == row["url"],
                "host mismatch",
            )
            yield proc, api, path


async def read(api):
    response = await api.get("/api/ghost/identities")
    require(response.status_code == 200, "identity read failed")
    rows = response.json()
    require(
        len(rows) == 1
        and rows[0]["current"] is True
        and rows[0]["id"] == "linden"
        and rows[0]["name"] == "Idle Linden",
        "identity mismatch",
    )
    return rows[0]["id"]


async def lifecycle(root, folder):
    async with console(root, folder, "first") as (proc, api, path):
        port = api.base_url.port
        async with launch(root, folder, "duplicate", port) as other:
            require(await asyncio.wait_for(other.wait(), 7) == REFUSED, "duplicate startup")
        # A single concurrent batch, with no idle-resetting status polls afterwards.

        async with asyncio.TaskGroup() as group:
            reads = [group.create_task(read(api)) for _ in range(CLIENTS)]
        ids = [task.result() for task in reads]
        last_read = time.monotonic()
        try:
            code = await asyncio.wait_for(proc.wait(), 16)
        except TimeoutError:
            # Preserve the failed idle result, then independently test explicit stop/restart.
            elapsed = time.monotonic() - last_read
            info = (await api.get("/api/host")).json()
            require(info["pid"] == proc.pid, "listener changed")
            outcome = {"idle_exit": False, "open": info["open"], "running": info["running"]}
            stop = await api.post("/api/host/stop", json={"force": True})
            require(stop.is_success and await asyncio.wait_for(proc.wait(), 7) == 0, "stop failed")
        else:
            elapsed = time.monotonic() - last_read
            notice = json.loads(await asyncio.wait_for(proc.stdout.readline(), 2))
            require(code == 0 and notice == {"host": "idle", "seconds": IDLE}, "unexpected exit")
            outcome = {"idle_exit": True}
        require(not path.exists(), "stale address after exit")
        with socket.socket() as probe:
            probe.settimeout(4)
            try:
                probe.connect(("127.0.0.1", port))
            except ConnectionRefusedError:
                pass
            else:
                raise RuntimeError("listener still open")

    async with console(root, folder, "restart") as (proc, api, path):
        require(set(ids) == {await read(api)}, "identity changed")
        stop = await api.post("/api/host/stop", json={"force": True})
        require(stop.is_success and await asyncio.wait_for(proc.wait(), 8) == 0, "stop failed")
        require(not path.exists() and not (folder / "attempt").exists(), "cleanup failed")
    return {
        **outcome,
        "clients": len(ids),
        "listen_backlog": [
            int((folder / f"backlog-{mode}").read_text(encoding="ascii"))
            for mode in ("first", "restart")
        ],
        "duplicate_refused": True,
        "idle_limit": IDLE,
        "elapsed": round(elapsed, 3),
        "port_released": outcome["idle_exit"],
        "port_released_after_stop": not outcome["idle_exit"],
        "identity_preserved": True,
    }


async def exercise(root):
    with tempfile.TemporaryDirectory(prefix="ghost-idle-") as base:
        try:
            async with asyncio.timeout(55):
                return await lifecycle(root, Path(base).resolve())
        except RuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001 - redact transport details
            import traceback

            lines = [
                str(frame.lineno)
                for frame in traceback.extract_tb(exc.__traceback__)
                if frame.filename == __file__
            ]
            raise RuntimeError(f"console check failed at {lines}: {type(exc).__name__}") from None


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        raise SystemExit(child(sys.argv[2], sys.argv[3], int(sys.argv[4])))
    from ghostco.native import checked

    report = asyncio.run(exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))))
    print(json.dumps(report))
    raise SystemExit(0 if report["idle_exit"] and report["elapsed"] >= IDLE else 1)
