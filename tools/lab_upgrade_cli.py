"""Offline migration exercise. Requires both installed launchers and the v0.1.0 tag."""

import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

if __package__:
    from . import lab_upgrade as lab
else:
    import lab_upgrade as lab

_check = lab._check
SETUP = ("setup", "--base-url", "http://localhost:11434/v1", "--model", "local")

# Loaded only in the isolated CLI processes. Check the actual import, even if an
# editable install or a launcher changes sys.path. Pause after one staged copy.
HOOK = """
import atexit, os, sys
from pathlib import Path

@atexit.register
def confirm():
    module = sys.modules.get("ghostco.cli")
    if module and Path(module.__file__).resolve() == Path(os.environ["EXPECTED_CLI"]):
        Path(os.environ["PROOF"]).touch()

def audit(event, args):
    if event in {"socket.connect", "socket.getaddrinfo"}:
        raise RuntimeError("offline only")
    if event == "shutil.copyfile" and "INTERRUPT_COPY" in os.environ:
        dest = Path(args[1])
        if any(p.startswith(".ghostco-stage-") for p in dest.parts):
            if hasattr(audit, "first") and audit.first.is_file():
                print("copying", flush=True)
                sys.stdin.readline()
                raise KeyboardInterrupt
            audit.first = dest

sys.addaudithook(audit)
"""


def _conflict(result, values):
    _check(not any(v in result.stdout + result.stderr for v in values), "settings disclosure")
    _check(result.returncode == 2 and "設定が競合" in result.stderr, "conflict")


def _locked(result):
    _check(result.returncode == 2 and "使用中" in result.stderr, "lock")


def _profile(home):
    policy = json.loads((home / "browser/work.json").read_bytes())
    rev = policy.get("revision")
    _check(
        policy.get("account") == "work"
        and policy.get("share") is False
        and isinstance(rev, str)
        and rev not in {"", "previous"}
        and (home / "browser/work/state").read_bytes() == b"profile",
        "profile",
    )


def _release(root):
    ledger = lab._release()
    archive = subprocess.check_output(
        ["git", "--no-replace-objects", "archive", "--format=zip", lab.COMMIT, "src/ghostco"],
        cwd=lab.ROOT,
        timeout=10,
        stderr=subprocess.PIPE,
    )
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        files.extractall(root)
    _check((root / "src/ghostco/ledger.py").read_bytes() == ledger, "release mismatch")
    (root / "ledger.py").write_bytes(ledger)
    (root / "sitecustomize.py").write_text(HOOK, encoding="utf8")


def _exe(name):
    path = shutil.which(name, path=sysconfig.get_path("scripts"))
    _check(path, "install both CLI entry points")
    return path


def _options(root, env, old):
    code = (root if old else lab.ROOT) / "src"
    proof = root / ("old-loaded" if old else "current-loaded")
    proof.unlink(missing_ok=True)
    return {
        "cwd": root,
        "encoding": "utf8",
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "env": dict(
            env,
            PYTHONPATH=os.pathsep.join(map(str, (root, code))),
            EXPECTED_CLI=str((code / "ghostco/cli.py").resolve()),
            PROOF=str(proof),
        ),
    }


def _cli(root, env, name, *args, old=False, expected=0):
    opts = _options(root, env, old)
    result = subprocess.run(
        [_exe(name), *args], check=False, stdin=subprocess.DEVNULL, timeout=12, **opts
    )
    _check(Path(opts["env"]["PROOF"]).exists(), "CLI provenance")
    _check(result.returncode == expected, f"{name} {args[0]} status {result.returncode}")
    return result


def _interrupt(root, env, source, target):
    args = ("migrate", source, target)
    opts = _options(root, dict(env, INTERRUPT_COPY="1"), False)
    with (
        subprocess.Popen([_exe("ghostco"), *args], stdin=subprocess.PIPE, **opts) as proc,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        try:
            ready = pool.submit(proc.stdout.readline).result(timeout=12)
            _check(ready.strip() == "copying" and not target.exists(), "copy barrier")
            _locked(_cli(root, env, "nekoshift", *args, old=True, expected=2))
            proc.communicate("stop\n", timeout=8)
            _check(proc.returncode == 130, "interrupt status")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
    _check(Path(opts["env"]["PROOF"]).exists(), "interrupted CLI provenance")
    _check(not target.exists() and not list(root.glob(".ghostco-stage-*")), "partial target")


def _seed(root, env, source):
    _cli(root, dict(env, NEKOSHIFT_HOME=str(source)), "nekoshift", *SETUP, old=True)
    job, token = json.loads(
        subprocess.check_output(
            [sys.executable, "-I", "-S", "-B", "-c", lab.OLD],
            input=json.dumps([lab.SITE, lab.OWNER, lab.POSTS, lab.REQUEST]).encode(),
            cwd=root,
            env=env,
            timeout=12,
            stderr=subprocess.PIPE,
        )
    )
    old = root / "old.sqlite3"
    with closing(sqlite3.connect(old.as_uri() + "?mode=ro", uri=True)) as db:
        rows = lab._match([r[0] for r in db.execute("SELECT key FROM posts")], lab.POSTS)
    projection = root / "projection.sqlite3"
    with closing(sqlite3.connect(projection)) as db, db:
        db.execute("CREATE TABLE receipts(site TEXT, owner TEXT, post_id TEXT)")
        db.executemany("INSERT INTO receipts VALUES(?,?,?)", rows)
    data = source / "data"
    (data / "v010.sqlite3").write_bytes(old.read_bytes())
    _cli(
        root,
        env,
        "ghostco",
        "export-receipts",
        projection,
        data / "received.json",
        "--table",
        "receipts",
    )
    (source / "browser/work").mkdir(parents=True)
    (source / "browser/work/state").write_bytes(b"profile")
    (source / "browser/work.json").write_text(
        json.dumps({"account": "work", "share": True, "revision": "previous"})
    )
    return job, token


def _verify(home, model, job, token):
    from ghostco.config import legacy_ids
    from ghostco.ledger import Ledger, Scope
    from ghostco.model import ModelConfig

    _profile(home)
    _check((home / "data/model.json").read_bytes() == model, "model copy")
    config = ModelConfig.load(home)
    _check((config.base_url, config.model) == (SETUP[2], SETUP[4]), "model settings")
    ids = legacy_ids(home, lab.SITE, lab.OWNER)
    _check(ids == set(lab.POSTS) and not legacy_ids(home, lab.SITE, "x" * 26), "receipts")
    path = home / "data/ledger.sqlite3"
    _check(not path.exists() and not (home / "data/v010.sqlite3").exists(), "ledger leak")
    scope = Scope(lab.SITE, lab.OWNER, "dm", "root")
    count = Ledger(path).import_posts(lab.SITE, lab.OWNER, ids)
    db = Ledger(path)
    again = db.import_posts(lab.SITE, lab.OWNER, ids)
    _check(count == len(ids) and again == 0, "reimport")
    _check(db.latest(scope) is None, "job revived")
    approved = db.decide(scope, job, token, True, *lab.REQUEST)
    _check(not approved, "approval revived")
    duplicates = sum(db.receive(scope, p, "workspace") is None for p in ids)
    new_post = db.receive(scope, "n" * 26, "workspace") is not None
    _check(duplicates == len(ids) and new_post, "deduplication")
    return {
        "imported": count,
        "reimported": again,
        "duplicates": duplicates,
        "old_approval": approved,
        "profile": True,
        "new_post": new_post,
    }


def _snapshot(home):
    return {p.relative_to(home): p.read_bytes() for p in home.rglob("*") if p.is_file()}


def run():
    with tempfile.TemporaryDirectory(prefix="ghost-cli-") as tmp:
        root = Path(tmp).resolve()
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
        env.update(
            HOME=tmp,
            USERPROFILE=tmp,
            TEMP=tmp,
            TMP=tmp,
            TMPDIR=tmp,
            PYTHONUTF8="1",
            PYTHONNOUSERSITE="1",
            PYTHONDONTWRITEBYTECODE="1",
        )
        _release(root)
        source, target, restored = root / ".nekoshift", root / ".ghostco", root / "restored"
        proof = _seed(root, env, source)
        before = _snapshot(source)
        model = before[Path("data/model.json")]
        left, right = root / "private-left", root / "private-right"
        conflict = dict(env, GHOSTCO_HOME=str(left), NEKOSHIFT_HOME=str(right))
        for name in ("ghostco", "nekoshift"):
            result = _cli(root, conflict, name, *SETUP, expected=2)
            _conflict(result, [left.name, right.name, tmp])
            _check(not left.exists() and not right.exists(), "conflicting write")

        _interrupt(root, env, source, target)
        (backup,) = root.glob(".ghostco-backup-*")
        _check(_snapshot(backup) == before == _snapshot(source), "rollback snapshot")
        _cli(root, env, "nekoshift", "restore", backup, restored)
        _cli(root, env, "ghostco", "migrate", source, target)
        (archive,) = set(root.glob(".ghostco-backup-*")) - {backup}
        _check(_snapshot(archive) == before == _snapshot(source), "backup")
        copied = _snapshot(target)
        repeat = _cli(root, env, "ghostco", "migrate", source, target, expected=2)
        _check("既存データ" in repeat.stderr and _snapshot(target) == copied, "repeat")
        return {
            "release": lab.COMMIT,
            "conflicts": 2,
            "lock_rejections": 1,
            "interrupted": True,
            "repeat_rejected": True,
            "migrated": _verify(target, model, *proof),
            "restored": _verify(restored, model, *proof),
        }


if __name__ == "__main__":
    try:
        print(json.dumps(run(), sort_keys=True))
    except (
        RuntimeError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
        sqlite3.Error,
        zipfile.BadZipFile,
    ) as error:
        sys.exit(f"CLI upgrade check failed ({type(error).__name__})")
