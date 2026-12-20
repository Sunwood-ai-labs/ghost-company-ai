"""Synchronous, single-owner case state. Workers receive disposable copies only."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

_ROLES = {
    "Research": ("research", ["read_registered_report", "submit_findings"]),
    "Dev": ("development", ["read_findings", "edit_private_copy_on_approval", "submit_patch"]),
    "QA": ("quality", ["verify_patch_ref", "run_tests_on_approval", "submit_test_result"]),
}
_LIMITS = {
    "seconds_including_approval": 900,
    "primary_model_calls": 24,
    "steps": 5,
    "rework_cycles": 1,
    "approval_ttl_seconds": 300,
}
_ROUTE = ("Research", "Dev", "QA", "Dev", "QA")
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_PRIVATE = re.compile(
    r"(?i)^(?:auth\.json|login\.json|session.*|\.docker|\.kube|\.pypirc|\.git|\.ssh|\.aws|\.gnupg|\.config|\.npmrc|\.netrc|\.env(?:\..*)?|"
    r"id_(?:rsa|ed25519).*|.*(?:secret|credential|cookie|storage[_-]?state|token|password).*|"
    r".*\.(?:pem|key|p12|pfx|kdbx))$"
)
_SECRET = re.compile(
    rb"(?i)-----BEGIN [A-Z ]*PRIVATE KEY|(?:ghp_|github_pat_|sk-|AKIA)[\w-]{16,}|"
    rb"(?:password|passwd|api[_-]?key|token|secret|authorization|cookie)[\"']?\s*[:=]\s*[\"']?[^\s\"']+"
)
# The ledger issues eight hex characters. Unicode word boundaries miss
# embedded tickets in languages without spaces. References travel separately.
_UNSAFE = re.compile(
    r"(?i)[<>\r\n\x00-\x1f]|://|cookie|session|bearer|token|authorization|password\s*[:=]|"
    r"secret|api[_ -]?key|approval|approve\b|認証|承認|確認番号|実行権限|原文|"
    r"[a-f0-9]{8}|raw[_ -]?page|page[_ -]?raw|login[_ -]?state|認可|ログイン状態|page[_ -]?(?:source|text|html)|storage[_ -]?state|\d{6,}|"
    r"\b(?:run|exec|execute|sudo|powershell|bash|curl|python)\b|実行して|命令|パスワード\s*[:=：]"
)
_MAX = 32 * 1024 * 1024


def progress(refs: tuple[str, ...], step: int) -> str:
    """Describe submitted artifacts only, without treating a QA record as a pass."""
    lines = [f"工程{i} {_ROUTE[i - 1]}　{ref}" for i, ref in enumerate(refs, 1)]
    report = ["確定した成果物", *(lines or ["なし"])]
    if len(refs) < step:
        end = 5 if step >= 4 else 3
        remaining = "、".join(f"工程{i} {_ROUTE[i - 1]}" for i in range(step, end + 1))
        report.append("未完了　" + remaining)
    return "\n".join(report)


class RosterError(ValueError):
    """Only fixed field names and known roles may be shown in a DM."""


def _require(ok: object) -> None:
    if not ok:
        raise ValueError("名簿・案件の工程・版または引き継ぎ内容を確認してください。")


def _unique(pairs: list) -> dict:
    result = dict(pairs)
    _require(len(pairs) == len(result))
    return result


def _identifier(value: str) -> str:
    _require(isinstance(value, str) and _ID.fullmatch(value))
    return value


@dataclass(frozen=True)
class Employee:
    id: str
    role: str
    environment_id: str
    profile_id: str | None
    allowed_actions: tuple[str, ...]


@dataclass(frozen=True)
class Roster:
    path: Path
    roster_rev: int
    project_id: str
    employees: tuple[Employee, ...]
    _digest: bytes

    @classmethod
    def load(cls, path: Path) -> Roster:
        path = Path(path).absolute()
        try:
            raw = path.read_bytes()
            data = json.loads(raw, object_pairs_hook=_unique)
            return cls._parse(path, raw, data)
        except RosterError:
            raise
        except (OSError, ValueError, RecursionError, TypeError):
            raise RosterError("社員名簿のファイル、JSON 形式と各項目を確認してください。") from None

    @classmethod
    def _parse(cls, path: Path, raw: bytes, data: dict) -> Roster:
        _require(
            isinstance(data, dict)
            and set(data)
            == {"roster_rev", "project_id", "max_active_jobs", "job_limits", "employees"}
        )
        rev = data["roster_rev"]
        _require(type(rev) is int and rev > 0)
        _require(type(data["max_active_jobs"]) is int and data["max_active_jobs"] == 1)
        limits = data["job_limits"]
        _require(limits == _LIMITS and all(type(v) is int for v in limits.values()))
        rows = data["employees"]
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise RosterError("社員名簿の employees に各担当を1人ずつ登録してください。")
        assigned = [row.get("id") for row in rows]
        for role_id in _ROLES:
            if assigned.count(role_id) != 1:
                raise RosterError(
                    f"社員名簿の {role_id} は1人だけ登録してください。担当の不足または重複があります。"
                )
        if len(rows) != len(_ROLES):
            raise RosterError(
                "社員名簿に未定義の担当がいます。employees の id を確認してください。"
            )
        employees = []
        for row in rows:
            name = row["id"]
            role, actions = _ROLES[name]
            keys = {"id", "role", "enabled", "environment_id", "allowed_actions"}
            if name == "Research":
                keys.add("profile_id")
                if not isinstance(row.get("profile_id"), str) or not _ID.fullmatch(
                    row["profile_id"]
                ):
                    raise RosterError("社員名簿の Research の profile_id を確認してください。")
            if row.get("enabled") is not True:
                raise RosterError(f"社員名簿の {name} が無効です。enabled を確認してください。")
            if row.get("role") != role or row.get("allowed_actions") != actions:
                raise RosterError(
                    f"社員名簿の {name} の role と allowed_actions を確認してください。"
                )
            if set(row) != keys:
                raise RosterError(f"社員名簿の {name} に不足または余分な項目があります。")
            employees.append(
                Employee(
                    name,
                    role,
                    _identifier(row["environment_id"]),
                    row.get("profile_id"),
                    tuple(actions),
                )
            )
        if len({e.environment_id.casefold() for e in employees}) != 3:
            raise RosterError("社員名簿の environment_id は担当ごとに分けてください。")
        return cls(
            path,
            rev,
            _identifier(data["project_id"]),
            tuple(employees),
            hashlib.sha256(raw).digest(),
        )

    def employee(self, role: str) -> Employee:
        try:
            if hashlib.sha256(self.path.read_bytes()).digest() != self._digest:
                raise RosterError(
                    "社員名簿が変更されました。登録内容を確認して新しく依頼してください。"
                )
        except OSError:
            raise RosterError("社員名簿を読み取れません。登録先を確認してください。") from None
        for employee in self.employees:
            if role in (employee.id, employee.role):
                return employee
        raise ValueError("担当者が特定できません。名簿を確認してください。")


def _safe_name(name: str) -> bool:
    for part in name.split("/"):
        _require(part and part not in (".", "..") and not re.search(r"[\\:\x00-\x1f]|[ .]$", part))
        _require(not re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", part))
        if _PRIVATE.fullmatch(part):
            return False
    return True


def _head(repo: Path) -> tuple[str, dict[str, bytes]]:
    def git(*args: str, data: bytes = b"") -> bytes:
        return subprocess.run(
            ["git", "--no-replace-objects", *args],
            cwd=repo,
            input=data,
            check=True,
            capture_output=True,
            timeout=10,
        ).stdout

    _require(not git("rev-parse", "--show-prefix").strip())
    files = {}
    size = 0
    blobs = []
    commit = git("rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
    for entry in git("ls-tree", "-rlz", commit).split(b"\0"):
        if not entry:
            continue
        info, raw_name = entry.split(b"\t", 1)
        mode, kind, oid, length = info.split()
        name = raw_name.decode()
        if mode not in (b"100644", b"100755") or kind != b"blob" or not _safe_name(name):
            continue
        size += int(length)
        _require(size <= _MAX and len(blobs) < 4096)
        blobs.append((name, oid, length))
    batch = io.BytesIO(
        git("cat-file", "--batch", data=b"".join(oid + b"\n" for _, oid, _ in blobs))
    )
    for name, oid, length in blobs:
        _require(batch.readline().split() == [oid, b"blob", length])
        content = batch.read(int(length))
        _require(batch.read(1) == b"\n")
        if not _SECRET.search(content):
            files[name] = content
    return commit, files


def _read(root: Path) -> dict[str, bytes]:
    files = {}
    size = 0
    pending = [root]
    for _ in range(8192):
        if not pending:
            return files
        path = pending.pop()
        info = path.lstat()
        _require(not getattr(info, "st_file_attributes", 0) & 1024)
        if path != root:
            _require(_safe_name(path.relative_to(root).as_posix()))
        if stat.S_ISDIR(info.st_mode):
            pending.extend(path.iterdir())
        else:
            _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and path != root)
            size += info.st_size
            _require(size <= _MAX and len(files) < 4096)
            content = path.read_bytes()
            _require(not _SECRET.search(content))
            files[path.relative_to(root).as_posix()] = content
    raise ValueError("作業コピーのファイル数が上限を超えています。")


def _encoded(files: dict[str, bytes]) -> dict[str, str]:
    return {name: base64.b64encode(data).decode() for name, data in files.items()}


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


class TeamCase:
    def __init__(
        self,
        home: Path,
        workspace: Path,
        roster_path: Path,
        case_id: str,
        job_id: str,
        checks: tuple[str, ...],
    ):
        self.roster = Roster.load(roster_path)
        self.case_id = _identifier(case_id)
        self.job_id = _identifier(job_id)
        _require(
            len(checks) <= 16
            and all(isinstance(c, str) and re.fullmatch("[A-Z][A-Z0-9_]{0,47}", c) for c in checks)
        )
        _require(len(set(checks)) == len(checks))
        self.checks = tuple(checks)
        commit, self._base = _head(Path(workspace))
        home = Path(home).resolve()
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(prefix="case-", dir=home))
        self._records: dict[str, bytes] = {}
        self._step = 0
        self._base_ref = self._seal("B", {"commit": commit, "files": _encoded(self._base)})
        self._artifact = self._base_ref
        self._candidate = self._base
        self._work: Path | None = None
        self._packet: dict | None = None
        self._closed = False
        self._verified_qa = False

    @property
    def step(self) -> int:
        return self._step

    @property
    def base_ref(self) -> str:
        return self._base_ref

    @property
    def artifact_ref(self) -> str:
        return self._artifact

    def _seal(self, kind: str, payload: dict) -> str:
        raw = _canonical(
            {
                "case_id": self.case_id,
                "job_id": self.job_id,
                "project_id": self.roster.project_id,
                "roster_rev": self.roster.roster_rev,
                "kind": kind,
                "step": self.step + (kind != "B"),
                "payload": payload,
            }
        )
        ref = kind + hashlib.sha256(raw).hexdigest()[:63]
        with (self.directory / (ref + ".json")).open("xb") as file:
            file.write(raw)
        self._records[ref] = raw
        return ref

    def verify(self) -> None:
        self.roster.employee("Research")
        for ref, raw in self._records.items():
            path = self.directory / (ref + ".json")
            _require(not path.is_symlink() and path.is_file() and path.read_bytes() == raw)
        if self._work is not None and self.step in (0, 2, 4):
            self._verified_qa = False
            _require(_read(self._work) == self._candidate)
            self._verified_qa = True

    def _expect(self, *steps: int) -> None:
        _require(not self._closed and self.step in steps)
        self.verify()

    def _advance(self, kind: str, summary: str, checks: list[str], **extra) -> str:
        if not (
            isinstance(summary, str)
            and summary.strip()
            and len(summary) <= 240
            and not _UNSAFE.search(summary)
        ):
            raise RosterError(
                "引き継ぎ要約を確認できません。1行240文字以内で機密や指示を含めないでください。"
            )
        _require(
            isinstance(checks, list)
            and all(c in self.checks for c in checks)
            and len(set(checks)) == len(checks)
        )
        ref = self._seal(
            kind,
            dict(
                base_ref=self.base_ref,
                previous=self.artifact_ref,
                summary=summary,
                checks=checks,
                **extra,
            ),
        )
        self._step += 1
        self._artifact = ref
        self._work = None
        self._verified_qa = False
        self._closed = self.step == 5 or extra.get("passed") is True
        self._packet = None
        if not self._closed:
            self._packet = {
                "case_id": self.case_id,
                "job_id": self.job_id,
                "step": self.step,
                "from": _ROUTE[self.step - 1],
                "to": _ROUTE[self.step],
                "roster_rev": self.roster.roster_rev,
                "base_ref": self.base_ref,
                "artifact_ref": ref,
                "summary": summary,
                "checks": checks.copy(),
            }
        return ref

    def handoff(self) -> dict:
        self.verify()
        _require(self._packet is not None)
        return json.loads(_canonical(self._packet))

    def validate_handoff(self, packet: dict) -> None:
        _require(
            isinstance(packet, dict)
            and isinstance(packet.get("checks"), list)
            and _canonical(packet) == _canonical(self.handoff())
        )

    def research(self, summary: str, checks: list[str]) -> str:
        self._expect(0)
        return self._advance("R", summary, checks)

    def _copy(self, *, baseline=False) -> Path:
        if self._work is None:
            role = "QA" if baseline else _ROUTE[self.step]
            root = Path(tempfile.mkdtemp(dir=self.directory, prefix=role + "-"))
            for name, content in self._candidate.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as file:
                    file.write(content)
            # Only the copy is mounted. Its enclosing case directory stays 0700.
            if os.name == "posix":
                writable = self.step in (1, 3)
                for path in (root, *root.rglob("*")):
                    if path.is_dir():
                        path.chmod(0o777 if writable else 0o755)
                    else:
                        path.chmod(0o666 if writable else 0o644)
            _require(_read(root) == self._candidate)
            self._work = root
        return self._work

    def dev_workspace(self) -> Path:
        self._expect(1, 3)
        return self._copy()

    def submit_patch(self, summary: str, checks: list[str]) -> str:
        self._expect(1, 3)
        _require(self._work is not None)
        files = _read(self._work)
        _require(files != self._candidate and files != self._base)
        changed = {n: b for n, b in files.items() if self._base.get(n) != b}
        deleted = sorted(self._base.keys() - files.keys())
        ref = self._advance("P", summary, checks, changed=_encoded(changed), deleted=deleted)
        self._candidate = {n: b for n, b in self._base.items() if n not in deleted} | changed
        return ref

    def baseline_workspace(self) -> Path:
        """Read-only input for a QA-only request. No submitted patch is implied."""
        self._expect(0)
        self.roster.employee("QA")
        return self._copy(baseline=True)

    def qa_workspace(self) -> Path:
        self._expect(2, 4)
        return self._copy()

    def record_qa(self, passed: bool, summary: str) -> str:
        _require(self._verified_qa)
        self._expect(2, 4)
        _require(type(passed) is bool and self._work is not None)
        return self._advance(
            "T", summary, self._packet["checks"], passed=passed, patch_ref=self.artifact_ref
        )
