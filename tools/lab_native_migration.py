"""Opt-in source retirement against a real, disposable loopback HostServer."""

import json
import os
import runpy
import subprocess
import sys
import tempfile
import threading
from contextlib import closing
from pathlib import Path


def require(ok, stage):
    if not ok:
        raise RuntimeError(stage)


def cycle(server, bot):
    from harness_agent.identity import take
    from harness_agent.memory import state

    service = server.background["agent"]
    old = service.lives[bot.id]
    marker = bot.directory / state.RETIRED
    fingerprint = bot.fingerprint
    require(old.alive and not old.paused and fingerprint and not marker.exists(), "initial life")
    stopped = take.retire(bot)
    require(stopped["paused_in_host"] and marker.is_file(), "retirement notification")
    require(not old.alive and bot.id not in service.lives, "life still registered")
    try:
        state.resolve(bot.id)
    except state.IdentityError as exc:
        require("has moved" in str(exc), "unexpected refusal")
    else:
        raise RuntimeError("retired identity resolved")

    resumed = take.unretire(bot)
    require(resumed["was_retired"] and resumed["resumed_in_host"], "resume notification")
    # A status endpoint could create a missing Life on demand. Inspect the registry first.
    new = service.lives[bot.id]
    require(new is not old and new.alive and not new.paused, "life not restarted")
    require(new.identity.fingerprint == fingerprint, "identity changed")
    require(not marker.exists() and state.resolve(bot.id) == bot.id, "reactivation")
    return {
        "paused_in_host": stopped["paused_in_host"],
        "old_alive": old.alive,
        "unregistered": True,
        "resolution_refused": True,
        "resumed_in_host": resumed["resumed_in_host"],
        "new_alive": new.alive,
        "new_paused": new.paused,
        "same_fingerprint": True,
    }


def child():
    folder = Path.cwd()
    require(
        sys.flags.isolated
        and sys.flags.no_site
        and sys.dont_write_bytecode
        and folder.name.startswith("ghost-migration-")
        and Path(os.environ["HOME"]) == folder
        and Path(os.environ["HARNESS_DATA"]) == folder / "harness"
        and Path(os.environ["HARNESS_HOME"]) == folder / "packages",
        "isolated home required",
    )
    sys.addaudithook(runpy.run_path(str(Path(__file__).with_name("lab_native_host.py")))["guard"])
    from harness import onboarding
    from harness.host import server as host
    from harness_agent.memory import state
    from harness_agent.runtime.life import Life

    def forbidden(*args, **kwargs):
        (folder / "attempt").touch()
        raise RuntimeError("agent execution forbidden")

    onboarding.prepare_agent = forbidden
    Life._run = forbidden
    data = folder / "harness"
    require(host.data() == data and not host.address_file(data).exists(), "unexpected home")
    bot = state.create("linden", display="Linden", settings={"agent.proactive": "off"})
    state.use(bot.id)
    (data / "models.json").write_text("[]", encoding="utf8")
    host.check_data()
    host.mark_data(data)
    with closing(host.TaskHost(data)) as app, host.HostServer(("127.0.0.1", 0), app) as server:
        path = host.address_file(data)
        address = {**server.state(), "token": server.token}
        require(
            address["pid"] == os.getpid()
            and address["url"] == f"http://127.0.0.1:{server.server_port}",
            "listener mismatch",
        )
        host.atomic_write(path, json.dumps(address), private=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        try:
            server.start_background()
            thread.start()
            result = cycle(server, bot)
        finally:
            if thread.is_alive():
                server.shutdown()
                thread.join(2)
                require(not thread.is_alive(), "listener shutdown")
            for service in list(server.background.values()):
                service.close()
            path.unlink(missing_ok=True)
    require(not (folder / "attempt").exists() and not any(folder.rglob(".git")), "unexpected work")
    (folder / "result.json").write_text(json.dumps(result), encoding="utf8")


def exercise(root):
    from ghostco import native

    with tempfile.TemporaryDirectory(prefix="ghost-migration-") as tmp:
        folder = Path(tmp).resolve()
        env = native.environment(folder)
        env.update(PATH=env["TEMP"], NO_PROXY="*")
        proc = subprocess.Popen(
            native.command(root, "--child", script=Path(__file__)),
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        try:
            _, errors = proc.communicate(timeout=18)
            if proc.returncode:
                lines = [
                    line
                    for line in errors.decode(errors="replace").splitlines()
                    if "lab_native_migration.py" in line
                ]
                raise RuntimeError(f"migration failed at {lines[-2:]}") from None
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=3)
        return json.loads((folder / "result.json").read_bytes())


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        child()
    else:
        from ghostco.native import checked

        print(json.dumps(exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])))))
