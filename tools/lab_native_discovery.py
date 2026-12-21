"""Measure pinned Harness discovery in a disposable home without launching any clients."""

import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch


def exercise(root: Path, *, cold=False):
    from ghostco.native import command, environment

    with tempfile.TemporaryDirectory(prefix="native-discovery-") as temp:
        env = environment(Path(temp))
        env["PATH"] = env["TEMP"]
        run = subprocess.run(
            command(root, "--cold" if cold else "--child", script=Path(__file__)),
            check=False,
            cwd=temp,
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        if run.returncode:
            raise RuntimeError(run.stderr[-1600:])
        return json.loads(run.stdout)


def _child(cold):
    base = Path.cwd().resolve()
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("isolated interpreter required")
    if not base.name.startswith("native-discovery-") or any(
        not Path(os.environ[key]).resolve().is_relative_to(base)
        for key in ("HOME", "USERPROFILE", "HARNESS_HOME", "HARNESS_DATA", "PATH")
    ):
        raise RuntimeError("disposable home required")
    denied = []

    def audit(event, args):
        if event.startswith(("socket.", "subprocess.", "os.startfile")) or event in {
            "os.exec",
            "os.spawn",
            "os.system",
            "os.posix_spawn",
            "os.fork",
        }:
            denied.append(event)
            raise RuntimeError(event)

    sys.addaudithook(audit)
    from harness import extensions, onboarding, packages, providers
    from harness.host import connectors
    from harness_external_agents import host, registry

    cli = base / "tmp" / "agy.exe"
    cli.touch()
    inventory = {"agy": str(cli), str(cli): str(cli)}
    catalog = {
        "version": "1.0",
        "agents": [
            {
                "id": "fixture",
                "name": "Fixture",
                "version": "1.2.3",
                "distribution": {"npx": {"package": "fixture@1.2.3"}},
            }
        ],
    }

    def snapshot():
        return {
            p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file()
        }

    steps = {}

    def measure(name, call):
        before = snapshot()
        result = call()
        after = snapshot()
        steps[name] = sorted(
            k for k in before.keys() | after.keys() if before.get(k) != after.get(k)
        )
        return result

    with (
        patch.object(registry.platform, "machine", return_value="AMD64"),
        patch.object(extensions, "modules", return_value=[host]),
        patch.object(packages.Packages, "ensure", side_effect=AssertionError("package install")),
        patch.object(providers, "which_agent", side_effect=inventory.get),
        patch.object(host.user_env, "which", side_effect=inventory.get),
        patch.object(onboarding, "_signed_in", return_value=None),
        patch.object(
            registry, "_open", return_value=io.BytesIO(json.dumps(catalog).encode())
        ) as net,
        patch.object(registry, "install", side_effect=ValueError("disabled")) as install,
    ):

        def states():
            return {row["id"]: row["state"] for row in connectors.agents(wait=False)}

        def prepare(name):
            return onboarding.prepare_agent(name, lambda message: None)

        def blocked():
            try:
                prepare("acp:fixture")
            except onboarding.Problem as exc:
                if "disabled" not in str(exc):
                    raise
                return
            raise AssertionError("installer boundary not reached")

        if cold:
            measure("cold_prepare", blocked)
            net.assert_called_once_with(registry.URL, 30)
            install.assert_called_once_with("fixture")
            return {
                "changes": steps,
                "denied": denied,
                "would_install": install.call_args.args[0],
                "installed": registry.installed("fixture") is not None,
            }

        initial = measure("list", states)
        net.assert_not_called()
        install.assert_not_called()
        more = measure("registry", onboarding.more_agents)
        net.assert_called_once_with(registry.URL, 30)
        measure("native", lambda: prepare("acp:antigravity"))
        manifest = registry.installed("antigravity")
        custom = measure("add", lambda: connectors.agent_add("sample", [str(cli)]))["id"]
        measure("configured", lambda: prepare(custom))
        final = measure("relist", states)
        install.assert_not_called()

        measure("blocked", blocked)
        install.assert_called_once_with("fixture")
        net.assert_called_once()
        return {
            "changes": steps,
            "initial": initial,
            "final": final,
            "denied": denied,
            "available": [row["provider"] for row in more],
            "native_argv": manifest["argv"] == [str(cli), "acp"],
            "custom_argv": host.configured()[custom]["argv"] == [str(cli)],
            "would_install": install.call_args.args[0],
            "installed": registry.installed("fixture") is not None,
        }


if __name__ == "__main__":
    if sys.argv[1:] in (["--child"], ["--cold"]):
        print(json.dumps(_child(sys.argv[1] == "--cold")))
    else:
        from ghostco.native import checked

        print(json.dumps(exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])))))
