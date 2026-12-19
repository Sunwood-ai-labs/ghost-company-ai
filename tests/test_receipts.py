import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from ghostco.config import legacy_ids
from ghostco.receipts import export_receipts


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "offline #1.db"
        self.target = self.root / "data" / "received.json"
        self.target.parent.mkdir()
        self.owner = "o" * 26
        self.post = "p" * 26
        self.site = "https://chat.invalid"
        self.sql("CREATE TABLE receipts(site, owner, post_id, token)")
        self.insert(self.site, self.owner, self.post)

    def sql(self, query, args=()):
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute(query, args)

    def insert(self, site, owner, post):
        self.sql("INSERT INTO receipts VALUES (?, ?, ?, 'sensitive')", (site, owner, post))

    def reject(self, table="receipts", **kwargs):
        with self.assertRaises(ValueError) as exc:
            export_receipts(self.source, self.target, table=table, **kwargs)
        self.assertNotIn("sensitive", str(exc.exception))
        self.assertFalse(self.target.exists())

    def test_round_trip(self):
        self.insert("https://CHAT.invalid:443/", self.owner, self.post)
        self.insert(self.site, "a" * 26, self.post)
        before = self.source.read_bytes(), self.source.stat().st_mtime_ns
        self.assertEqual(export_receipts(self.source, self.target, table="receipts"), 2)
        self.assertEqual(before, (self.source.read_bytes(), self.source.stat().st_mtime_ns))
        self.assertEqual(set(self.root.iterdir()), {self.source, self.target.parent})
        self.assertEqual(
            json.loads(self.target.read_text("utf-8")),
            [
                {"site": self.site, "owner": user, "post_id": self.post}
                for user in ("a" * 26, self.owner)
            ],
        )
        self.assertEqual(legacy_ids(self.root, self.site, self.owner), {self.post})
        if os.name != "nt":
            self.assertEqual(self.target.stat().st_mode & 0o077, 0)

    def test_custom_columns(self):
        self.sql(
            'CREATE TABLE "group" AS SELECT site AS url, owner AS uid, post_id AS pid FROM receipts'
        )
        count = export_receipts(
            self.source, self.target, table="group", site="url", owner="uid", post="pid"
        )
        self.assertEqual(count, 1)
        self.assertEqual(legacy_ids(self.root, self.site, self.owner), {self.post})

    def test_schema(self):
        self.sql("CREATE VIEW v AS SELECT * FROM receipts")
        self.sql("CREATE TABLE g(site, owner, post_id AS (owner))")
        for table in ("v", "g", "missing", "sqlite_schema", "receipts; DROP TABLE sensitive"):
            self.reject(table)
        for post in ("rowid", "absent", "owner", "sensitive--", "post_id\n", "投稿"):
            self.reject(post=post)

    def test_invalid_row_after_valid(self):
        for row in (
            ("https://sensitive@chat.invalid", self.owner, self.post),
            (None, self.owner, self.post),
            (self.site, "sensitive", self.post),
            (self.site, self.owner, b"a" * 26),
            (self.site, self.owner, "A" * 26),
        ):
            self.insert(*row)
            self.reject()
            self.sql("DELETE FROM receipts WHERE rowid > 1")

    def test_sidecars(self):
        for suffix in ("-wal", "-shm", "-journal"):
            path = Path(str(self.source) + suffix)
            path.write_bytes(b"sensitive")
            self.reject()
            self.assertEqual(path.read_bytes(), b"sensitive")
            path.unlink()

    def test_existing_output(self):
        self.target.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            export_receipts(self.source, self.target, table="receipts")
        self.assertEqual(self.target.read_bytes(), b"keep")

    def test_hardlink(self):
        (self.root / "alias").hardlink_to(self.source)
        self.reject()

    def test_invalid_source(self):
        self.source.write_bytes(b"sensitive")
        self.reject()
        self.source.unlink()
        self.reject()
        self.assertFalse(self.source.exists())
        self.source.mkdir()
        self.reject()

    def test_live_wal_is_rejected_without_checkpoint(self):
        with closing(sqlite3.connect(self.source)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.execute("INSERT INTO receipts SELECT * FROM receipts")
            db.commit()
            wal = Path(str(self.source) + "-wal")
            before = self.source.read_bytes(), wal.read_bytes()
            self.assertTrue(before[1])
            self.reject()
            self.assertEqual(before, (self.source.read_bytes(), wal.read_bytes()))

    def test_unrelated_invalid_text_not_decoded(self):
        self.sql("UPDATE receipts SET token=CAST(x'FF' AS TEXT)")
        self.assertEqual(export_receipts(self.source, self.target, table="receipts"), 1)
        self.assertEqual(legacy_ids(self.root, self.site, self.owner), {self.post})

    def test_empty_table(self):
        self.sql("DELETE FROM receipts")
        self.assertEqual(export_receipts(self.source, self.target, table="receipts"), 0)
        self.assertEqual(json.loads(self.target.read_text("utf-8")), [])
