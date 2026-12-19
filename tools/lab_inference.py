"""Run the installed CLI against a disposable Mattermost and local Ollama."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import closing, contextmanager
from pathlib import Path

import httpx

from ghostco.host import IMAGE
from tools.acceptance import exercise
from tools.lab_mattermost import Lab, docker, lab, local_site
from tools.lab_observe import observe_conversation, observe_directory

MODEL = "qwen2.5:3b"


class Failure(Exception):
    """Only fixed diagnostics or numeric exit codes may be printed."""


def phase(name: str) -> None:
    print("STEP", name, flush=True)


def completions(cid: str) -> int:
    # Ollama's HTTP access log can be on either stream. Never relay raw logs.
    logs = subprocess.run(
        ["docker", "--host", "unix:///var/run/docker.sock", "logs", cid],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=10,
        check=True,
        env={"PATH": os.environ["PATH"]},
    )
    return len(re.findall(rb'\|\s*200\s*\|[^\n]*\bPOST\s+"/v1/chat/completions"', logs.stdout))


@contextmanager
def ollama():
    phase("create Ollama")
    cid = docker(
        "create",
        "-p",
        "127.0.0.1::11434",
        "-e",
        "OLLAMA_NO_CLOUD=1",
        "ollama/ollama:latest",
        timeout=240,
    )
    try:
        docker("start", cid)
        site = local_site(docker("port", cid, "11434/tcp"))
        phase("Ollama readiness")
        with httpx.Client(base_url=site, trust_env=False, timeout=2) as client:
            for _ in range(30):
                try:
                    if client.get("/api/version").is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(1)
            else:
                raise Failure("Ollama did not become ready")
        phase("download " + MODEL)
        docker("exec", cid, "ollama", "pull", MODEL, timeout=420)
        yield cid, site + "/v1"
    finally:
        docker("rm", "-fv", cid)


async def ready(mm: Lab, proc: asyncio.subprocess.Process) -> None:
    # Never repeat the write request to compensate for a startup race.
    await asyncio.sleep(2)
    root = (await mm.post("!status"))["id"]
    async with asyncio.timeout(25):
        for _ in range(40):
            if proc.returncode is not None:
                raise Failure(f"serve exited {proc.returncode}")
            if any(p["user_id"] == mm.bot and p["root_id"] == root for p in await mm.posts()):
                return
            await asyncio.sleep(0.5)
    raise Failure("no bot reply to readiness command")


def probe(mm: Lab, workspace: Path, report: dict) -> None:
    with (
        httpx.Client(
            base_url=mm.site + "/api/v4/",
            timeout=8,
            trust_env=False,
            headers={"Authorization": "Bearer " + mm.admin},
        ) as client,
        observe_directory(workspace) as confirm_empty,
    ):
        exercise(client, workspace, mm.owner, mm.bot, report, before_approval=confirm_empty)


async def run_cli(mm: Lab, folder: Path, cli: str, base: str, *, exercise_dm=None) -> None:
    workspace = folder / "work"
    workspace.mkdir()
    # The Docker host runs Python as uid 65534. The parent remains mode 0700.
    workspace.chmod(0o777)
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(folder),
        "LANG": "C.UTF-8",
        "GHOSTCO_HOME": str(folder / "state"),
        "GHOSTCO_WORKSPACE": str(workspace),
    }
    phase("ghostco setup")
    result = await asyncio.to_thread(
        subprocess.run,
        [cli, "setup", "--base-url", base, "--model", MODEL],
        env=env,
        cwd=folder,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=20,
        check=False,
    )
    if result.returncode:
        raise Failure(f"setup exited {result.returncode}")
    phase("ghostco serve and owner DM readiness")
    proc = await asyncio.create_subprocess_exec(
        cli,
        "serve",
        env=env | mm.cli_env(),
        cwd=folder,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    report = {}
    try:
        await ready(mm, proc)
        phase("owner DM and exact proposal" if exercise_dm is None else "natural language owner DM")
        try:
            if exercise_dm is None:
                await asyncio.to_thread(probe, mm, workspace, report)
            else:
                await exercise_dm(mm, workspace, report)
        except Exception:
            if proc.returncode is not None:
                print("serve exit", proc.returncode, file=sys.stderr)
            phase("synthetic probe terminal=" + report.get("terminal", "unobserved"))
            verify = folder / "state" / "data" / "ledger.sqlite3"
            if verify.is_file():
                with closing(
                    sqlite3.connect(verify.as_uri() + "?mode=ro", uri=True, timeout=2)
                ) as db:
                    print(
                        "job states and call counts",
                        db.execute("SELECT state,calls FROM jobs").fetchall(),
                    )
                    print(
                        "delivery stages", db.execute("SELECT kind,ok FROM deliveries").fetchall()
                    )
            if report.get("content_matches"):
                phase("failed during same-thread follow-up")
            elif report.get("exact_code"):
                phase("failed during approval or write verification")
            else:
                phase("failed before approval (identity, workspace, or exact proposal)")
            raise
        if proc.returncode is not None:
            raise Failure(f"serve exited {proc.returncode}")
    finally:
        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), 15)
            except TimeoutError:
                proc.kill()
                await asyncio.wait_for(proc.wait(), 5)
                raise Failure("serve required forced shutdown") from None


def verify_receipt(state: Path) -> None:
    databases = list(state.rglob("host.sqlite3"))
    if len(databases) != 1:
        raise Failure("expected one host receipt database")
    with closing(sqlite3.connect(databases[0].as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        if db.execute("SELECT state FROM receipts").fetchall() != [("DONE",)]:
            raise Failure("expected exactly one completed host execution")


async def main() -> None:
    cli = shutil.which("ghostco")
    if sys.platform != "linux" or not cli:
        raise Failure("requires Linux and installed ghostco on PATH")
    phase("pull Docker execution image")
    docker("pull", IMAGE, timeout=180)
    with tempfile.TemporaryDirectory(prefix="ghostco-lab-") as folder, ollama() as (cid, base):
        phase("disposable Mattermost and PostgreSQL")
        async with lab() as mm:
            async with observe_conversation(base) as (observed, check):
                try:
                    await run_cli(mm, Path(folder).resolve(), cli, observed)
                finally:
                    phase(
                        f"model requests={check.calls} last={check.response} original_in_followup={check.included}"
                    )
            if not check.included:
                raise Failure("missing original request in follow-up history")
            phase("host receipt")
            verify_receipt(Path(folder).resolve() / "state")
            phase("Ollama access log")
            count = completions(cid)
            if count < 3 or count != check.calls:
                raise Failure(f"found {count} successful chat requests, expected at least three")
            phase("cleanup")
    print(
        f"PASS {MODEL} chat_requests={count} preapproval_entries=0 exact_code=true "
        "preapproval_events=0 host_done=1 files=1 content_matches=true "
        "same_thread_followup=true history_verified=true cleanup=true"
    )


def diagnostic(error: Exception) -> str:
    if isinstance(error, Failure):
        return str(error)
    frames = " ".join(
        f"{Path(f.filename).stem}.{f.name}:{f.lineno}"
        for f in traceback.extract_tb(error.__traceback__)
        if Path(f.filename).name in {"lab_inference.py", "lab_mattermost.py", "acceptance.py"}
    )
    status = (
        f" HTTP {error.response.status_code}" if isinstance(error, httpx.HTTPStatusError) else ""
    )
    return f"{type(error).__name__}{status} {frames}"


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - redact at CLI boundary
        print("FAIL", diagnostic(exc), file=sys.stderr)
        sys.exit(1)
