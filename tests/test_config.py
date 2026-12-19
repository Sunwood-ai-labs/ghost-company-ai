import json
import os
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ghostco.config import Settings, home_dir, instance_lock, legacy_ids, migrate, restore
from ghostco.ledger import Ledger, Scope


class ConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.old = self.root / ".nekoshift"
        self.new = self.root / ".ghostco"
        self.work = self.root / "work"
        self.work.mkdir()
        self.old.mkdir(mode=0o700)
        (self.old / "data").mkdir()
        self.owner = "o" * 26
        self.site = "https://chat.invalid"
        self.post = "p" * 26
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "HOME": str(self.root),
                    "USERPROFILE": str(self.root),
                    "NEKOSHIFT_WORKSPACE": str(self.work),
                    "MM_URL": self.site,
                    "MM_OWNER_ID": self.owner,
                    "MM_BOT_TOKEN": "sensitive-value",
                },
            )
        )
        for name in list(os.environ):
            if name.startswith(("NEKOSHIFT_", "GHOSTCO_")) and name != "NEKOSHIFT_WORKSPACE":
                del os.environ[name]

    def fixture(self):
        (self.old / "data/model.json").write_text('{"model":"local"}')
        (self.old / "data/approvals.json").write_text('{"code":"123456","expires":9999999999}')
        (self.old / "browser").mkdir()
        (self.old / "browser/work.json").write_text(
            '{"revision":"previous","account":"work","share":true}'
        )
        (self.old / "browser/work").mkdir()
        (self.old / "browser/work/state").write_bytes(b"profile")
        records = [
            {"site": self.site, "owner": self.owner, "post_id": self.post},
            {"site": self.site, "owner": "b" * 26, "post_id": "c" * 26},
            {"site": "https://other.invalid", "owner": self.owner, "post_id": "d" * 26},
        ]
        (self.old / "data/received.json").write_text(json.dumps(records + records))

    def test_aliases_and_conflicts(self):
        old = Settings.environment()
        self.assertEqual(old.home, self.old)
        self.assertNotIn("sensitive-value", repr(old))
        os.environ.update(GHOSTCO_WORKSPACE=str(self.work), GHOSTCO_HOME=str(self.old))
        self.assertEqual(Settings.environment(), old)
        for key in ("NEKOSHIFT_HOME", "GHOSTCO_WORKSPACE", "NEKOSHIFT_MM_BOT_TOKEN"):
            with self.subTest(key=key), patch.dict(os.environ, {key: "other-secret"}):
                with self.assertRaises(ValueError) as err:
                    Settings.environment()
                self.assertNotIn("other-secret", str(err.exception))
                self.assertNotIn("sensitive-value", str(err.exception))

    def test_reject_unsafe_workspace_and_url(self):
        for work in (
            self.root,
            self.old,
            self.old / "data",
            self.root / "missing",
            Path("relative"),
            Path(self.root.anchor),
        ):
            with (
                patch.dict(os.environ, NEKOSHIFT_WORKSPACE=str(work)),
                self.assertRaises(ValueError),
            ):
                Settings.environment()
        for url in (
            "http://remote.invalid",
            "https://a/api/v4/",
            "https://u:p@host",
            "https://a:bad",
        ):
            with patch.dict(os.environ, MM_URL=url), self.assertRaises(ValueError):
                Settings.environment()
        with patch.dict(os.environ, MM_URL="http://[::1]:8065/"):
            self.assertEqual(Settings.environment().site, "http://[::1]:8065")

    def test_scoped_migration(self):
        self.fixture()
        backup = migrate(self.old, self.new)
        self.assertTrue((backup / "data/approvals.json").exists())
        self.assertFalse((self.new / "data/approvals.json").exists())
        self.assertEqual((self.new / "browser/work/state").read_bytes(), b"profile")
        policy = json.loads((self.new / "browser/work.json").read_text())
        self.assertEqual(policy["account"], "work")
        self.assertFalse(policy["share"])
        self.assertNotEqual(policy["revision"], "previous")
        with self.assertRaises(ValueError):
            home_dir()
        with patch.dict(os.environ, GHOSTCO_HOME=str(self.new)):
            cfg = Settings.environment()
        ids = legacy_ids(cfg.home, cfg.site, cfg.owner)
        self.assertEqual(ids, {self.post})
        db = Ledger(cfg.ledger)
        scope = Scope(self.site, self.owner, "channel", "thread")
        self.assertEqual(db.import_posts(self.site, self.owner, ids), 1)
        self.assertEqual(db.import_posts(self.site, self.owner, ids), 0)
        self.assertIsNone(db.receive(scope, self.post, str(self.work)))
        self.assertFalse(db.decide(scope, "old", "123456", True, "run", "request", "code"))
        self.assertIsNone(db.latest(scope))
        with self.assertRaises(ValueError):
            migrate(self.old, self.new)

    def test_interrupted_transfer_and_restore(self):
        self.fixture()
        copy = shutil.copyfile

        def interrupt(source, target):
            if ".ghostco-stage-" in str(target):
                raise KeyboardInterrupt
            return copy(source, target)

        with (
            patch("ghostco.config.shutil.copyfile", side_effect=interrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            migrate(self.old, self.new)
        self.assertFalse(self.new.exists())
        self.assertEqual(Settings.environment().home, self.old)
        (backup,) = self.root.glob(".ghostco-backup-*")
        rollback = self.root / "rollback"
        restore(backup, rollback)
        self.assertEqual(legacy_ids(rollback, self.site, self.owner), {self.post})
        self.assertFalse((rollback / "data/approvals.json").exists())
        migrate(rollback, self.new)
        self.assertEqual((self.new / "data/model.json").read_text(), '{"model":"local"}')

    def test_lock_between_processes(self):
        code = """from ghostco.config import instance_lock
from pathlib import Path
import sys
try:
    with instance_lock(Path(sys.argv[1]), Path(sys.argv[2])):
        pass
except RuntimeError:
    sys.exit(42)
"""
        with instance_lock(self.old, self.work):
            with self.assertRaises(RuntimeError):
                migrate(self.old, self.new)
            for home, work in ((self.new, self.work), (self.old, self.root / "other")):
                result = subprocess.run(
                    [sys.executable, "-c", code, str(home), str(work)],
                    check=False,
                    timeout=10,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 42, result.stderr)
        with instance_lock(self.new, self.work):
            pass

    def test_bad_records_fail_closed(self):
        (self.old / "data/received.json").write_text('["sensitive-value"]')
        with self.assertRaises(ValueError) as err:
            migrate(self.old, self.new)
        self.assertNotIn("sensitive-value", str(err.exception))
        self.assertFalse(self.new.exists())

    def test_no_export_or_live_ledger(self):
        with self.assertRaises(ValueError):
            migrate(self.old, self.new)
        self.fixture()
        (self.old / "data/ledger.sqlite3").touch()
        with self.assertRaises(ValueError):
            migrate(self.old, self.new)
        self.assertFalse(self.new.exists())

    def test_backup_interruption_does_not_publish_partial_copy(self):
        self.fixture()
        with (
            patch("ghostco.config.shutil.copyfile", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            migrate(self.old, self.new)
        self.assertFalse(self.new.exists())
        self.assertEqual(list(self.root.glob(".ghostco-backup-*")), [])
        self.assertEqual(legacy_ids(self.old, self.site, self.owner), {self.post})

    def test_hardlink_in_profile(self):
        self.fixture()
        (self.old / "browser/alias").hardlink_to(self.old / "browser/work/state")
        with self.assertRaises(ValueError):
            migrate(self.old, self.new)
        self.assertFalse(self.new.exists())

    def command(self, name, *args):
        executable = shutil.which(name, path=sysconfig.get_path("scripts"))
        self.assertIsNotNone(executable, "install the package before testing CLI entry points")
        return subprocess.run(
            [executable, *args],
            cwd=self.root,
            capture_output=True,
            check=False,
            timeout=7,
            encoding="utf8",
            env=dict(os.environ, PYTHONUTF8="1"),
        )

    def test_both_entry_points_and_export(self):
        old_db = self.root / "snapshot.db"
        with closing(sqlite3.connect(old_db)) as db, db:
            db.execute("CREATE TABLE inbox(url TEXT, member TEXT, item TEXT, body TEXT)")
            db.execute(
                "INSERT INTO inbox VALUES(?,?,?,?)",
                (self.site, self.owner, self.post, "not exported"),
            )
        setup = self.command(
            "nekoshift", "setup", "--base-url", "http://localhost:11434/v1", "--model", "local"
        )
        self.assertEqual(setup.returncode, 0, setup.stderr)
        export = self.command(
            "ghostco",
            "export-receipts",
            old_db,
            self.old / "data/received.json",
            "--table",
            "inbox",
            "--site-column",
            "url",
            "--owner-column",
            "member",
            "--post-column",
            "item",
        )
        self.assertEqual(export.returncode, 0, export.stderr)
        move = self.command("ghostco", "migrate", self.old, self.new)
        self.assertEqual(move.returncode, 0, move.stderr)
        (archive,) = self.root.glob(".ghostco-backup-*")
        destination = self.root / "restored"
        restore = self.command("nekoshift", "restore", archive, destination)
        self.assertEqual(restore.returncode, 0, restore.stderr)
        for folder in (self.old, self.new, destination):
            self.assertEqual(legacy_ids(folder, self.site, self.owner), {self.post})
            self.assertNotIn("not exported", (folder / "data/received.json").read_text())
            self.assertEqual(
                json.loads((folder / "data/model.json").read_bytes())["model"], "local"
            )
        with (
            patch.dict(os.environ, NEKOSHIFT_HOME=str(self.new)),
            instance_lock(self.new, self.work),
        ):
            for name in ("ghostco", "nekoshift"):
                blocked = self.command(name, "serve")
                self.assertEqual(blocked.returncode, 2)
                self.assertIn("使用中", blocked.stderr)

    def test_no_silent_use_of_foreign_receipt_database(self):
        path = self.old / "data/old.db"
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE legacy(receipt TEXT)")
        with self.assertRaises(ValueError):
            legacy_ids(self.old, self.site, self.owner)
        current = self.old / "data/ledger.sqlite3"
        path.rename(current)
        before = current.read_bytes()
        with self.assertRaises(ValueError):
            Ledger(current)
        self.assertEqual(current.read_bytes(), before)
