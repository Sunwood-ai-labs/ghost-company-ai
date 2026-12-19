"""Single-event-loop execution host. Only the trusted router may call execute."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import shutil
import signal
import sqlite3
import stat
import sys
import tempfile
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

State = Literal["DONE", "FAILED", "CANCELLED", "UNKNOWN"]
UNCONFIRMED = "変更は未確認"
OUTPUT_LIMIT = 16384
IMAGE = "python:3.12-slim"
PYTEST_IMAGE = "ghostco-pytest:3.12"


@dataclass(frozen=True)
class Request:
    run_id: str
    request_id: str
    code: str
    context: str
    workspace: Path
    readonly: bool
    digest: str
    image: str = IMAGE


@dataclass(frozen=True)
class Result:
    state: State
    output: str = ""
    changes: str = UNCONFIRMED
    paths: tuple[str, ...] = ()


@dataclass
class _Active:
    stop: asyncio.Event
    task: asyncio.Task[Result]


def _seal(req: Request) -> bytes:
    fields = [
        req.run_id,
        req.request_id,
        req.code,
        req.context,
        str(req.workspace),
        req.readonly,
        req.digest,
        req.image,
    ]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).digest()


def _snapshot(root: Path) -> dict[str, bytes] | None:
    files: dict[str, bytes] = {}
    remaining = 256 * 1024 * 1024
    try:
        todo = [root]
        for _ in range(10001):
            if not todo:
                return files
            path = todo.pop()
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
                return None
            if stat.S_ISDIR(info.st_mode):
                for child in path.iterdir():
                    todo.append(child)
                    if len(todo) > 10000:
                        return None
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                remaining -= info.st_size
                if remaining < 0:
                    return None
                with path.open("rb") as stream:
                    files[path.relative_to(root).as_posix()] = hashlib.file_digest(
                        stream, "sha256"
                    ).digest()
            else:
                return None
    except OSError:
        return None
    return None


def _changed_names(before: dict, after: dict) -> list[str]:
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def _observed_paths(before: dict | None, after: dict | None) -> tuple[str, ...]:
    if before is None or after is None:
        return ()
    names = _changed_names(before, after)
    if len(names) > 20 or any(not path.isprintable() or len(path) > 256 for path in names):
        return ()
    return tuple(names)


def _changes(before: dict | None, after: dict | None) -> str:
    if before is None or after is None:
        return UNCONFIRMED
    names = _changed_names(before, after)
    if not names:
        return "変更0件"
    lines = [f"変更{len(names)}件（実行前からの差分、帰属不明）"]
    for name in names[:20]:
        action = "追加" if name not in before else "削除" if name not in after else "変更"
        safe = json.dumps(name, ensure_ascii=False)[1:-1].encode("utf8", "replace").decode()
        lines.append(f"{action} {safe[:256]}")
    if len(names) > 20:
        lines.append(f"残り{len(names) - 20}件")
    return "\n".join(lines)


def _environment() -> dict[str, str]:
    return {"SystemRoot": os.environ["SystemRoot"]} if os.name == "nt" else {}


class _ProcessGroup:
    """Attach Windows children before sending any code over stdin."""

    def __init__(self, pid: int):
        self.pid = pid
        if os.name == "nt":
            import ctypes
            from ctypes.wintypes import HANDLE

            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateJobObjectW.restype = kernel.OpenProcess.restype = HANDLE
            self.kernel = kernel
            self.job = HANDLE(kernel.CreateJobObjectW(None, None))
            process = HANDLE(kernel.OpenProcess(0x101, False, pid))
            try:
                if (
                    not process
                    or not self.job
                    or not kernel.AssignProcessToJobObject(self.job, process)
                ):
                    self.close()
                    raise OSError("Cannot secure process tree")
            finally:
                if process:
                    kernel.CloseHandle(process)

    def kill(self) -> None:
        if os.name == "nt":
            if not self.kernel.TerminateJobObject(self.job, 1):
                raise OSError("Termination unconfirmed")
        else:
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def close(self) -> None:
        if os.name == "nt" and self.job:
            self.kernel.CloseHandle(self.job)


async def _pipe(proc: asyncio.subprocess.Process, code: str) -> str:
    assert proc.stdin and proc.stdout
    proc.stdin.write(code.encode())
    proc.stdin.close()
    output = bytearray()
    async for chunk in _chunks(proc.stdout):
        output.extend(chunk[: OUTPUT_LIMIT + 1 - len(output)])
    await proc.wait()
    suffix = "\n（出力を省略）" if len(output) > OUTPUT_LIMIT else ""
    return output[:OUTPUT_LIMIT].decode("utf8", "replace") + suffix


async def _chunks(stream: asyncio.StreamReader):
    for _ in range(sys.maxsize):
        chunk = await stream.read(65536)
        if not chunk:
            break
        yield chunk


async def _docker(cli: list[str], *args: str, timeout: float = 5) -> str:
    proc = await asyncio.create_subprocess_exec(
        *cli,
        *args,
        env=_environment(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        stdin=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        if proc.returncode is None:
            proc.kill()
        await asyncio.wait_for(proc.wait(), 2)
        raise
    if proc.returncode:
        raise OSError("Docker command failed")
    return out.decode().strip()


def _container(req: Request) -> list[str]:
    if any(c in str(req.workspace) for c in ',"\r\n'):
        raise ValueError("Unsupported mount path")
    mount = f"type=bind,src={req.workspace},dst=/work,bind-recursive=disabled"
    if req.readonly:
        mount += ",readonly"
    return [
        "create",
        "--pull=never",
        "--interactive",
        "--name",
        "ghostco-" + req.run_id,
        "--network=none",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=64",
        "--memory=256m",
        "--memory-swap=256m",
        "--cpus=1",
        "--user=65534:65534",
        "--workdir=/work",
        "--mount",
        mount,
        "--log-driver=none",
        "--entrypoint=python",
        req.image,
        "-I",
        "-X",
        "utf8",
        "-B",
        "-u",
        "-",
    ]


class Host:
    def __init__(self, home: Path, *, unsafe_local: bool = False, image: str = IMAGE):
        if image not in (IMAGE, PYTEST_IMAGE) or (unsafe_local and image != IMAGE):
            raise ValueError("実行環境の設定を確認してください。")
        self.image = image
        self.home = Path(home).resolve()
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._unsafe_local = unsafe_local is True
        self._issued: dict[str, bytes] = {}
        self._active: dict[str, _Active] = {}
        self._db = sqlite3.connect(self.home / "host.sqlite3", timeout=2)
        with self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS receipts("
                "run_id TEXT PRIMARY KEY, state TEXT NOT NULL, changes TEXT NOT NULL)"
            )

            self._db.execute(
                "CREATE TABLE IF NOT EXISTS containers("
                "run_id TEXT PRIMARY KEY, cid TEXT NOT NULL UNIQUE)"
            )

    def close(self) -> None:
        self._db.close()

    def prepare(
        self, workspace: Path, code: str, context: str, *, readonly: bool = False
    ) -> Request:
        root = Path(workspace).resolve(strict=True)
        if not root.is_dir() or self.home.is_relative_to(root):
            raise ValueError("作業先にホストの記録を含めることはできません")
        req = Request(
            uuid.uuid4().hex,
            uuid.uuid4().hex,
            code,
            context,
            root,
            readonly,
            hashlib.sha256(code.encode()).hexdigest(),
            self.image,
        )
        self._issued[req.run_id] = _seal(req)
        return req

    def lookup(self, run_id: str) -> Result | None:
        row = self._db.execute(
            "SELECT state, changes FROM receipts WHERE run_id=?", (run_id,)
        ).fetchone()
        return Result(row[0], changes=row[1]) if row else None

    async def refresh(self, run_id: str) -> Result | None:
        """Recover a lost exit receipt. Never start, stop or remove a container here."""
        receipt = self.lookup(run_id)
        if (
            not receipt
            or receipt.state != "UNKNOWN"
            or self._unsafe_local
            or run_id in self._active
            or not re.fullmatch(r"[0-9a-f]{32}", run_id)
        ):
            return receipt
        row = self._db.execute("SELECT cid FROM containers WHERE run_id=?", (run_id,)).fetchone()
        docker = shutil.which("docker")
        if not docker or not row or not re.fullmatch(r"[0-9a-f]{64}", row[0]):
            return receipt
        cid = row[0]
        try:
            with tempfile.TemporaryDirectory(dir=self.home) as config:
                observed = await _docker(
                    [docker, "--config", config],
                    "inspect",
                    "--type=container",
                    "--format",
                    "{{.Id}} {{.Name}} {{.State.Status}} {{.State.ExitCode}}",
                    cid,
                    timeout=4,
                )
        except (OSError, ValueError):
            return receipt
        match = re.fullmatch(rf"{cid} /ghostco-{run_id} exited (0|[1-9][0-9]{{0,2}})", observed)
        if not match or int(match[1]) > 255:
            return receipt
        state = "DONE" if match[1] == "0" else "FAILED"
        # Another observer can have committed a stronger result during the query.
        with self._db:
            self._db.execute(
                "UPDATE receipts SET state=?, changes=? WHERE run_id=? AND state='UNKNOWN'",
                (state, UNCONFIRMED, run_id),
            )
        return self.lookup(run_id)

    def _save(self, run_id: str, result: Result) -> Result:
        with self._db:
            self._db.execute(
                "UPDATE receipts SET state=?, changes=? WHERE run_id=?",
                (result.state, result.changes, run_id),
            )
        return result

    async def stop(self, run_id: str) -> Result:
        active = self._active.get(run_id)
        if active:
            active.stop.set()
            return await asyncio.shield(active.task)
        if self._issued.pop(run_id, None) is not None:
            with self._db:
                self._db.execute(
                    "INSERT INTO receipts VALUES (?, 'CANCELLED', '変更0件')", (run_id,)
                )
        return self.lookup(run_id) or Result("UNKNOWN")

    async def execute(self, request: Request, timeout: float) -> Result:
        request = replace(request)
        run_id = request.run_id
        seal = self._issued.pop(run_id, None)
        if seal is None or seal != _seal(request):
            return Result("FAILED", "未発行、使用済み、または要求内容が一致しません")
        with self._db:
            self._db.execute("INSERT INTO receipts VALUES (?, 'UNKNOWN', ?)", (run_id, UNCONFIRMED))
        stop = asyncio.Event()
        task = asyncio.create_task(self._run(request, seal, timeout, stop))
        self._active[run_id] = _Active(stop, task)
        task.add_done_callback(lambda _: self._active.pop(run_id, None))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            stop.set()
            await asyncio.shield(task)
            raise

    async def _run(self, req: Request, seal: bytes, timeout: float, stop: asyncio.Event) -> Result:
        deadline = asyncio.get_running_loop().time() + timeout
        if not math.isfinite(timeout) or timeout <= 0 or (self._unsafe_local and req.readonly):
            return self._save(
                req.run_id, Result("FAILED", "期限または読み取り専用設定を確認してください")
            )
        before = await asyncio.to_thread(_snapshot, req.workspace)
        result = Result("FAILED")
        try:
            if req.workspace.resolve(strict=True) != req.workspace or seal != _seal(req):
                result = Result("FAILED", "実行対象が変わりました")
            elif stop.is_set():
                result = Result("CANCELLED")
            elif self._unsafe_local:
                result = Result("UNKNOWN")
                result = await self._launch(req, deadline, stop)
            else:
                docker = shutil.which("docker")
                if not docker:
                    raise FileNotFoundError
                with tempfile.TemporaryDirectory(dir=self.home) as config:
                    cli = [docker, "--config", config]
                    # A cold engine may need to unpack its local image before it can create the container.
                    remaining = deadline - asyncio.get_running_loop().time()
                    if remaining <= 0:
                        raise TimeoutError
                    cid = await _docker(cli, *_container(req), timeout=min(remaining, 30))
                    if not re.fullmatch(r"[0-9a-f]{64}", cid):
                        raise ValueError("コンテナ ID が不正です")
                    recorded = False
                    try:
                        with self._db:
                            self._db.execute(
                                "INSERT INTO containers VALUES (?,?)", (req.run_id, cid)
                            )
                        result = Result("UNKNOWN")
                        result = await self._launch(req, deadline, stop, cli, cid)
                        if result.state != "UNKNOWN":
                            # Retain exit evidence even if the host dies during cleanup.
                            self._save(req.run_id, result)
                            recorded = True
                    finally:
                        if not recorded:
                            # Stop any remaining process but retain the Docker exit record.
                            await _docker(cli, "kill", cid)
                        else:
                            await _docker(cli, "rm", "-f", cid)
        except (OSError, ValueError) as exc:
            reason = (
                "実行環境の応答期限を超えました"
                if isinstance(exc, TimeoutError)
                else "実行環境または終了記録を確認できません"
            )
            result = Result(result.state, reason)
        after = await asyncio.to_thread(_snapshot, req.workspace)
        return self._save(
            req.run_id,
            Result(
                result.state, result.output, _changes(before, after), _observed_paths(before, after)
            ),
        )

    async def _launch(
        self,
        req: Request,
        deadline: float,
        stop: asyncio.Event,
        cli: list[str] | None = None,
        cid: str = "",
    ) -> Result:
        if stop.is_set():
            return Result("CANCELLED")
        if asyncio.get_running_loop().time() >= deadline:
            return Result("FAILED", "実行期限を過ぎています")
        args = (
            [*cli, "start", "-ai", cid]
            if cli
            else [
                getattr(sys, "_base_executable", sys.executable)
                if os.name == "nt"
                else sys.executable,
                "-I",
                "-X",
                "utf8",
                "-B",
                "-u",
                "-",
            ]
        )
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=self.home if cli else req.workspace,
            env=_environment(),
            start_new_session=os.name != "nt",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            group = None if cli else _ProcessGroup(proc.pid)
        except OSError:
            proc.kill()
            await asyncio.wait_for(proc.wait(), 2)
            raise
        pipe = asyncio.create_task(_pipe(proc, req.code))
        interrupt = asyncio.create_task(stop.wait())
        try:
            await asyncio.wait(
                [pipe, interrupt],
                timeout=max(0, deadline - asyncio.get_running_loop().time()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            stopping = proc.returncode is None and not pipe.done()
            if group:
                group.kill()
            elif stopping and cli:
                await _docker(cli, "kill", cid)
            output = await asyncio.wait_for(pipe, 3)
            rc = proc.returncode
            if cli:
                status = await _docker(
                    cli, "inspect", "--format", "{{.State.Status}} {{.State.ExitCode}}", cid
                )
                if not status.startswith("exited "):
                    return Result("UNKNOWN")
                rc = int(status.split()[1])
            if stopping and rc == (137 if cli else 1 if os.name == "nt" else -9):
                return Result(
                    "CANCELLED" if stop.is_set() else "FAILED", output + "\n実行を停止しました"
                )
            return Result("DONE" if rc == 0 else "FAILED", output)
        finally:
            interrupt.cancel()
            if group:
                group.close()
            if proc.returncode is None:
                proc.kill()
                await asyncio.wait_for(proc.wait(), 2)
            if not pipe.done():
                pipe.cancel()
