"""In-place runtime recovery, separate from transfer's archive restore and unretire."""

import json
import os
from pathlib import Path
from types import SimpleNamespace


class _LabHost:
    """Stand in for the resident service. Readiness requires a usable state file."""

    def __init__(self, path):
        self.path = path
        self.background = {"agent": self}
        self.errors = {}
        self.starts = []

    def restart_background(self, name):
        self.starts.append(name)
        try:
            json.loads(self.path.read_bytes())
        except FileNotFoundError:
            self.errors = {"target": "missing life-state.json"}
        else:
            self.errors = {}

    def life(self, identity):
        return SimpleNamespace(alive=identity not in self.errors)

    def problems(self):
        return {"agent": "startup failed"} if self.errors else {}


def _files(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def exercise() -> dict:
    for key in ("HOME", "HARNESS_HOME", "HARNESS_DATA"):
        if not os.environ.get(key) or not Path(os.environ[key]).resolve().is_relative_to(
            Path.cwd()
        ):
            raise ValueError("disposable home required")

    from harness_agent.runtime import recover

    base = recover.state.agents_root().resolve()
    logs = recover.data().resolve() / "logs"
    if not all(path.is_relative_to(Path.cwd()) for path in (base, logs)):
        raise ValueError("unexpected native paths")
    base.mkdir(parents=True, exist_ok=False)
    target, peer = base / "target", base / "peer"
    for folder in (target, peer):
        folder.mkdir()
        (folder / "identity.json").write_bytes(json.dumps({"id": folder.name}).encode())
        (folder / "SOUL.md").write_bytes(b"keep")
    path = target / "life-state.json"
    original = b'{"truncated":'
    path.write_bytes(original)
    (peer / path.name).write_bytes(b'{"healthy":true}')
    before = _files(peer)
    protected = _files(target)
    del protected[Path(path.name)]
    assert recover.state.identities() == ["peer", "target"]
    logs.mkdir(exist_ok=True)
    (logs / "host.log").write_bytes(b"target: state unavailable\n")
    host = _LabHost(path)
    calls = []

    def diagnose(server, **details):
        calls.append(details)
        if server is host and details["identity_errors"] == {"target": "missing life-state.json"}:
            path.write_bytes(b"{}")
            return "rebuilt fixture state"
        return "unexpected failure"

    result = recover.recover_host(host, identity="target", diagnose=True, diagnose_fn=diagnose)
    (saved,) = target.glob("life-state.json.corrupt.*")
    assert saved.read_bytes() == original
    assert path.read_bytes() == b"{}"
    assert result["ok"] and result["recovered"] and result["mode"] == "agent"
    assert not result["identity_errors"] and not result["problems"]
    assert result["diagnosis"] == "rebuilt fixture state"
    assert result["log_tail"] == "target: state unavailable"
    assert result["healed"] == [f"target: quarantined corrupt {path.name} -> {saved.name}"]
    assert calls == [
        {
            "identity_id": "target",
            "identity_errors": {"target": "missing life-state.json"},
            "problems": {"agent": "startup failed"},
            "tail": result["log_tail"],
            "healed": result["healed"],
        }
    ]
    assert host.starts == ["agent", "agent"]
    again = recover.recover_host(host, identity="target")
    assert again["ok"] and again["mode"] == "deterministic" and not again["healed"]
    assert host.starts == ["agent"] * 3
    assert _files(peer) == before
    assert _files(target) == {**protected, Path(saved.name): original, Path(path.name): b"{}"}
    return {
        "quarantined": saved.name,
        "original_bytes": saved.stat().st_size,
        "diagnosis": result["diagnosis"],
        "fixture_restarts": len(host.starts),
        "recheck": again["mode"],
        "peer_files": len(before),
    }
