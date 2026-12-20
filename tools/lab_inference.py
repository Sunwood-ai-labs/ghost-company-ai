"""Run the installed CLI against a disposable Mattermost and local Ollama."""

from __future__ import annotations

import argparse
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
from tools.drive_evidence import record
from tools.lab_mattermost import Lab, docker, lab, local_site
from tools.lab_observe import observe_conversation, observe_directory

MODEL = "qwen2.5:3b"
DIALOGUE_MODEL = "qwen3:4b-instruct-2507-q4_K_M"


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
def ollama(model: str = MODEL):
    if model not in (MODEL, DIALOGUE_MODEL):
        raise ValueError("unknown lab model")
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
        phase("download " + model)
        docker("exec", cid, "ollama", "pull", model, timeout=420)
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
            for post in await mm.posts():
                if post["user_id"] == mm.bot and post["root_id"] == root:
                    if "```" in post["message"]:
                        raise Failure("fenced readiness response")
                    await record(mm, post)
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


async def consult_and_meter(mm: Lab, ledger: Path) -> None:
    """Reconcile real provider usage with the exact owner DM, without recording its text."""
    phase("three simultaneous read-only opinions and private usage")
    root = (await mm.post("!consult テストの確認手順について、短い助言を一文だけください。"))["id"]

    async def reply(contains: str, seconds: int) -> str:
        async with asyncio.timeout(seconds):
            for _ in range(seconds * 2):
                for post in await mm.posts():
                    if post["user_id"] != mm.bot or post["root_id"] != root:
                        continue
                    message = post["message"]
                    if "```" in message or "!approve " in message:
                        raise Failure("unexpected consultation message")
                    body = await record(mm, post)
                    if any(m in body for m in ("!approve ", "FAILED　", "EXPIRED　")):
                        raise Failure("unexpected approval or failed consultation")
                    if contains in body:
                        if not post["props"].get("ghostco_drive") or body == message:
                            raise Failure("missing stored report")
                        if contains == "DONE　" and (
                            post["props"].get("ghostco_kind") != "result"
                            or message != "作業が完了しました。"
                            or not body.startswith("DONE　J-")
                        ):
                            raise Failure("unexpected consultation delivery")
                        return body
                await asyncio.sleep(0.5)
        raise Failure("missing owner DM report")

    result = await reply("DONE　", 105)
    label = "モデル=" + MODEL
    if result.count("出力参照=") != 3 or result.count(label) != 3:
        raise Failure("missing role opinions")
    await mm.post("!usage", root=root)
    report = await reply("モデル呼び出し", 12)
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        rows = db.execute(
            "SELECT role,model,outcome,input_tokens,output_tokens FROM model_calls ORDER BY rowid"
        ).fetchall()
        jobs = db.execute("SELECT state,calls FROM jobs ORDER BY rowid").fetchall()
    if len(rows) < 6 or sum(c for _, c in jobs) != len(rows) or jobs[-1] != ("DONE", 3):
        raise Failure("meter totals disagree")
    if not all(role == "single" for role, *_ in rows[:-3]):
        raise Failure("single-model accounting mismatch")
    if any(
        name != MODEL or outcome != "success" or not a or not b for _, name, outcome, a, b in rows
    ):
        raise Failure("missing actual token counts")
    if {r[0] for r in rows[-3:]} != {"research", "dev", "qa"} or "合計3回" not in report:
        raise Failure("incorrect role count")
    for role, _, _, a, b in rows[-3:]:
        block = (
            re.escape(f"{role} 1回（成功1")
            + r"[^\n]*\n"
            + re.escape(f"実測（API報告） 入力{a} token / 出力{b} token")
        )
        if not re.search(block, report):
            raise Failure("owner DM usage mismatch")
    if report.count("推定費用 1回分不明") != 3:
        raise Failure("unknown price was not preserved")
    print(
        f"PASS usage model={MODEL} calls={len(rows)} input_tokens={sum(r[3] for r in rows)} "
        f"output_tokens={sum(r[4] for r in rows)} consultation=3 price=unknown",
        flush=True,
    )


async def run_cli(
    mm: Lab, folder: Path, cli: str, base: str, *, exercise_dm=None, model: str = MODEL
) -> None:
    if model not in (MODEL, DIALOGUE_MODEL) or (exercise_dm is None and model != MODEL):
        raise ValueError("unknown model for this lab")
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
        [cli, "setup", "--base-url", base, "--model", model],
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
                await consult_and_meter(mm, folder / "state/data/ledger.sqlite3")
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


async def main(*, local_employee: bool = False) -> None:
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
            if count < 6 or count != check.calls:
                raise Failure(f"found {count} successful chat requests, expected at least six")
            if local_employee:
                from tools.lab_local_employee import exercise as run_employee

                phase("switch to a local employee in Mattermost")
                try:
                    await run_employee(mm, Path(folder).resolve() / "local-employee", base, MODEL)
                finally:
                    requests = completions(cid) - count
                    phase(f"local employee successful model requests={requests}")
                if requests != 1:
                    raise Failure("local employee did not use exactly one additional completion")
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
        if Path(f.filename).name
        in {"lab_inference.py", "lab_mattermost.py", "acceptance.py", "lab_local_employee.py"}
    )
    status = (
        f" HTTP {error.response.status_code}" if isinstance(error, httpx.HTTPStatusError) else ""
    )
    return f"{type(error).__name__}{status} {frames}"


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument(
            "--local-employee",
            action="store_true",
            help="Also switch to native OpenCode in the owner DM",
        )
        asyncio.run(main(local_employee=parser.parse_args().local_employee))
    except Exception as exc:  # noqa: BLE001 - redact at CLI boundary
        print("FAIL", diagnostic(exc), file=sys.stderr)
        sys.exit(1)
