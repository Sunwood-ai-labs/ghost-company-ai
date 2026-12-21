"""Compile the pinned desktop CLI launcher and exercise it without the desktop app."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ghostco import native

_SUFFIX = ".exe" if os.name == "nt" else ""
_PROBE = """import json, os, sys
print(json.dumps([sys.argv[1:], os.environ["HARNESS_HOST_COMMAND"]]))
raise SystemExit(37)
"""


def _python(runtime, source, env):
    folder = runtime / "python"
    if os.name == "nt":
        folder.mkdir(exist_ok=True)
        base = Path(sys.base_prefix)
        exe = folder / "python.exe"
        if not exe.exists():
            shutil.copy2(base / exe.name, exe)
            for dll in base.glob("*.dll"):
                shutil.copy2(dll, folder)
        paths = [base / "Lib", base / "DLLs", source]
        exe.with_suffix("._pth").write_text(
            "".join(f"{path}\n" for path in paths), encoding="utf-8"
        )
    else:
        exe = folder / "bin/python3"
        exe.parent.mkdir(parents=True, exist_ok=True)
        if not exe.exists():
            shutil.copy2(sys.executable, exe)
        env["PYTHONPATH"] = str(source)
    return exe


def _run(args, cwd, env):
    return subprocess.run(
        args,
        check=False,
        cwd=cwd,
        env=env,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=20,
    )


def exercise(home: Path) -> dict:
    root = native.checked(home)
    source = root / "packages/app/shell/launcher/src/main.rs"
    with tempfile.TemporaryDirectory(prefix="native-launcher-") as temp:
        work = Path(temp).resolve()
        app = work / "検証 App"
        runtime = app / "runtime"
        launcher = runtime / "bin" / ("harness" + _SUFFIX)
        launcher.parent.mkdir(parents=True)
        build = _run(
            ["rustc", "--edition", "2021", source, "-o", launcher],
            work,
            dict(os.environ, TMP=temp, TEMP=temp, TMPDIR=temp),
        )
        if build.returncode:
            raise RuntimeError(build.stderr.decode(errors="replace")[-1500:])
        env = native.environment(work / "home")
        env["PATH"] = env["TEMP"]
        # Windows ._pth ignores PYTHONDONTWRITEBYTECODE. Keep caches off the pinned tree.
        for relative in ("src", "packages/agent"):
            shutil.copytree(root / relative, runtime / relative)
        python = _python(runtime, runtime / "src", env)
        results = {}
        for name in ("ghost", "agent"):
            direct = _run([python, "-m", "harness", name, "list"], work, env)
            actual = _run([launcher, name, "list"], work, env)
            if direct.returncode or actual.returncode or direct.stdout != actual.stdout:
                raise AssertionError(
                    f"{name}: direct={direct.returncode}, launcher={actual.returncode}, "
                    f"{direct.stderr[-600:]!r} {actual.stderr[-600:]!r}"
                )
            results[name] = {"exit": actual.returncode, "stdout": actual.stdout.decode().strip()}

        # Only this phase substitutes a recording module for the real harness.
        probe = work / "fixture"
        probe.mkdir()
        (probe / "harness.py").write_text(_PROBE, encoding="utf-8")
        _python(runtime, probe, env)
        fixtures = {}
        words = ["日本語 と space", "", 'a"b']
        for case, host in (
            ("default", [str(app / ("the-harness" + _SUFFIX)), "--host"]),
            ("override", ["指定 コマンド", "--host"]),
        ):
            if case == "override":
                env["HARNESS_HOST_COMMAND"] = json.dumps(host, ensure_ascii=False)
            run = _run([launcher, *words], work, env)
            if run.returncode != 37:
                raise AssertionError((case, run.returncode, run.stderr[-600:]))
            argv, command = json.loads(run.stdout)
            if argv != words or json.loads(command) != host:
                raise AssertionError((case, argv, command))
            fixtures[case] = {"argv": argv, "host": json.loads(command), "exit": run.returncode}
        return {"native": results, "fixture": fixtures}


if __name__ == "__main__":
    print(json.dumps(exercise(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))))
