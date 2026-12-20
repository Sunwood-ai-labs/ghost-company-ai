"""Exercise the released v0.1.0 ledger and current offline upgrade path."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "refs/tags/v0.1.0"
COMMIT = "f595918ea590b71cffff808effe7ae723afdf387"
SHA256 = "73e8dbc2bc0be04e2a123506336eaa59894dd9316f748bd6a8178f99dcb20cd4"
SITE = "https://chat.example.invalid"
OWNER = "o" * 26
POSTS = ["a" * 26, "b" * 26]
REQUEST = ["run", "request", "print(1)"]

# Only the pinned, standard-library-only release module is on the old import path.
OLD = """
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from ledger import Ledger, Scope
site, owner, posts, request = json.load(sys.stdin)
scope = Scope(site, owner, "dm", "root")
db = Ledger(Path("old.sqlite3"))
first = db.receive(scope, posts[0], "workspace")
db.begin(first.job_id)
db.finish(first.job_id, "DONE")
job = db.receive(scope, posts[1], "workspace")
db.begin(job.job_id)
token = db.issue(job.job_id, *request)
if db.get(job.job_id).state != "WAITING":
    raise RuntimeError("no waiting job")
# Positive control on a disposable copy leaves the original approval live.
shutil.copyfile(db.path, "control.sqlite3")
if not Ledger(Path("control.sqlite3")).decide(scope, job.job_id, token, True, *request):
    raise RuntimeError("invalid control approval")
print(json.dumps([job.job_id, token]))
"""


def _release():
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT, timeout=5)

    if git("rev-parse", "--verify", TAG + "^{commit}").decode().strip() != COMMIT:
        raise ValueError("unexpected v0.1.0 commit")
    source = git("show", COMMIT + ":src/ghostco/ledger.py")
    if hashlib.sha256(source).hexdigest() != SHA256:
        raise ValueError("unexpected v0.1.0 ledger")
    return source


def _match(keys, posts):
    # v0.1.0 retains only the digest. Require a bijection with known lab inputs.
    rows = [(SITE, OWNER, post) for post in posts]
    index = {hashlib.sha256(json.dumps(row).encode()).digest(): row for row in rows}
    if set(keys) != index.keys() or len(keys) != len(rows) or len(index) != len(rows):
        raise ValueError("receipt mismatch")
    return [index[key] for key in keys]


def _check(condition, label):
    if not condition:
        raise RuntimeError(label)


def _upgrade(root, job, token):
    from ghostco.config import legacy_ids, migrate, restore
    from ghostco.ledger import Ledger, Scope
    from ghostco.receipts import export_receipts

    old = root / "old.sqlite3"
    original = old.read_bytes()
    with closing(sqlite3.connect(old.as_uri() + "?mode=ro", uri=True)) as db:
        keys = [row[0] for row in db.execute("SELECT key FROM posts")]
    rows = _match(keys, POSTS)
    source = root / "source"
    source.mkdir(mode=0o700)
    data = source / "data"
    data.mkdir(mode=0o700)
    # The live ledger filename is deliberately rejected by migrate().
    (data / "v010.sqlite3").write_bytes(original)
    projection = root / "projection.sqlite3"
    with closing(sqlite3.connect(projection)) as db, db:
        db.execute("CREATE TABLE receipts(site TEXT, owner TEXT, post_id TEXT)")
        db.executemany("INSERT INTO receipts VALUES(?,?,?)", rows)
    count = export_receipts(projection, data / "received.json", table="receipts")
    _check(count == len(POSTS), "export count")
    target = root / "migrated"
    backup = migrate(source, target)
    _check((backup / "data/v010.sqlite3").read_bytes() == original, "backup changed")
    restored = restore(backup, root / "restored")
    scope = Scope(SITE, OWNER, "dm", "root")
    report = {"release": COMMIT, "ledger_sha256": SHA256, "exported": count}
    for home in (target, restored):
        ids = legacy_ids(home, SITE, OWNER)
        _check(ids == set(POSTS) and not legacy_ids(home, SITE, "x" * 26), "owner scope")
        path = home / "data/ledger.sqlite3"
        _check(not path.exists() and not (home / "data/v010.sqlite3").exists(), "ledger leak")
        ledger = Ledger(path)
        _check(ledger.import_posts(SITE, OWNER, ids) == count, "import")
        ledger = Ledger(path)
        _check(ledger.import_posts(SITE, OWNER, ids) == 0, "restart")
        _check(ledger.latest(scope) is None, "job revived")
        _check(not ledger.decide(scope, job, token, True, *REQUEST), "approval revived")
        for post in POSTS:
            _check(ledger.receive(scope, post, "workspace") is None, "duplicate queued")
        _check(ledger.receive(scope, "n" * 26, "workspace") is not None, "new post blocked")
        report[home.name] = {"duplicates": count, "old_approval": False, "new_post": True}
    _check(old.read_bytes() == original, "old ledger changed")
    return report


def run():
    source = _release()
    with tempfile.TemporaryDirectory(prefix="ghost-upgrade-") as tmp:
        root = Path(tmp).resolve()
        (root / "ledger.py").write_bytes(source)
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
        env.update(HOME=tmp, USERPROFILE=tmp, TEMP=tmp, TMP=tmp, TMPDIR=tmp)

        def isolated(code, payload):
            return json.loads(
                subprocess.check_output(
                    [sys.executable, "-I", "-S", "-B", "-c", code],
                    input=json.dumps(payload).encode(),
                    cwd=root,
                    env=env,
                    timeout=15,
                )
            )

        proof = isolated(OLD, [SITE, OWNER, POSTS, REQUEST])
        return isolated(
            "import json, sys; from pathlib import Path; "
            "base, proof = json.load(sys.stdin); "
            "sys.path[:0] = [base + '/src', base + '/tools']; "
            "from lab_upgrade import _upgrade; "
            "print(json.dumps(_upgrade(Path.cwd(), *proof)))",
            [str(ROOT), proof],
        )


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
