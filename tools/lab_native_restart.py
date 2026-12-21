"""One interrupted disposable console, followed by an explicit operator restart."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import tempfile
import traceback
from pathlib import Path

import httpx

from ghostco import native, native_console

if __package__:
    from .lab_native_idle import console, launch, read, require
else:
    from lab_native_idle import console, launch, read, require


def owned(folder, path, proc, row):
    require(
        folder.name.startswith("ghost-idle-restart-")
        and path.resolve() == folder / "harness" / "host" / "host.json"
        and proc.returncode is None
        and row["pid"] == proc.pid
        and native_console._address(path) == row,
        "host ownership mismatch",
    )


async def stopped(root, folder):
    env = native.environment(folder)
    env.update(PATH=env["TEMP"], NO_PROXY="*")
    proc = await asyncio.create_subprocess_exec(
        *native.command(root, "status", "10", script=Path(native_console.__file__)),
        cwd=folder,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        **({"creationflags": 0x08000000} if os.name == "nt" else {}),
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), 8)
        require(proc.returncode == 0 and out.strip() == b"stopped", "incorrect stale status")
    finally:
        if proc.returncode is None:
            proc.kill()
            await asyncio.wait_for(proc.wait(), 3)


def reserve(port):
    # A bound, non-listening socket keeps stale-key probes away from unrelated listeners.
    probe = socket.socket()
    try:
        if os.name == "nt":
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        probe.bind(("127.0.0.1", port))
        return probe
    except BaseException:
        probe.close()
        raise


async def lifecycle(root, folder):
    async with console(root, folder, "first") as (proc, api, path):
        before = await read(api)
        port = api.base_url.port
        old = native_console._address(path)
        require(old["url"] == str(api.base_url).rstrip("/"), "address changed")
        owned(folder, path, proc, old)
        proc.kill()
        require(await asyncio.wait_for(proc.wait(), 4) != 0, "expected abrupt exit")

    require(native_console._address(path) == old, "missing stale address")
    with reserve(port):
        await stopped(root, folder)
        require(native_console._address(path) == old, "status changed stale address")
        async with launch(root, folder, "restart", port) as proc:
            head = await asyncio.wait_for(proc.stdout.readline(), 12)
            require(head, "restart failed")
            announced = json.loads(head)
            new = native_console._address(path)
            owned(folder, path, proc, new)
            require(
                announced["pid"] == proc.pid
                and announced["host"] == new["url"]
                and new["token"] != old["token"],
                "invalid replacement host",
            )
            async with httpx.AsyncClient(
                base_url=new["url"], trust_env=False, timeout=3, follow_redirects=False
            ) as api:
                key = "X-Session-API-Key"
                api.headers[key] = new["token"]
                info = (await api.get("/api/host")).json()
                require(info["pid"] == proc.pid and info["url"] == new["url"], "wrong host")
                denied = await api.get("/api/ghost/identities", headers={key: old["token"]})
                require(denied.status_code == 401, "old credential accepted")
                require(await read(api) == before, "identity changed")
                owned(folder, path, proc, new)
                stop = await api.post("/api/host/stop", json={"force": False})
                require(stop.is_success, "stop refused")
                new_port = api.base_url.port
            require(await asyncio.wait_for(proc.wait(), 5) == 0, "stop failed")
        require(not path.exists() and not (folder / "attempt").exists(), "cleanup failed")
        with socket.socket() as probe:
            probe.settimeout(4)
            try:
                probe.connect(("127.0.0.1", new_port))
            except ConnectionRefusedError:
                pass
            else:
                raise RuntimeError("replacement listener still open")
    return {
        "interrupted": True,
        "stale_status": "stopped",
        "identity_preserved": True,
        "old_key_status": denied.status_code,
        "clean_stop": True,
        "ports_released": True,
    }


async def exercise(root):
    with tempfile.TemporaryDirectory(prefix="ghost-idle-restart-") as base:
        try:
            async with asyncio.timeout(22):
                return await lifecycle(root, Path(base).resolve())
        except Exception as exc:  # noqa: BLE001 - redact transport details
            line = traceback.extract_tb(exc.__traceback__)[-1].lineno
            raise RuntimeError(f"restart check failed at {line}: {type(exc).__name__}") from None


if __name__ == "__main__":
    root = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
    print(json.dumps(asyncio.run(exercise(root))))
