import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from ghostco.ledger import BudgetExceeded, Busy, Ledger, Scope


class NativeLedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "ledger.db"
        self.now = 1000
        self.db = Ledger(self.path, lambda: self.now)
        self.scope = Scope("private-site", "private-owner", "private-channel", "private-root")
        self.other = replace(self.scope, root="other-root")
        self.route = "ab" * 32

    def start(self):
        return self.db.receive_native(self.scope, self.scope.root, "dev", self.route, root=True)

    def reply(self, post="private-reply", role="dev"):
        return self.db.receive_native(self.scope, post, role, self.route, root=False)

    def test_binding_and_deduplication(self):
        job = self.start()
        self.assertIsNone(self.start())
        self.assertEqual(self.db.latest(self.scope), job)
        self.assertEqual(Ledger(self.path).native_binding(self.scope), ("dev", self.route))
        for key in ("site", "owner", "channel", "root"):
            self.assertIsNone(self.db.native_binding(replace(self.scope, **{key: "other"})))
        with self.assertRaises(Busy):
            self.reply("wrong-role", "qa")
        self.assertIsNone(self.reply("wrong-role"))
        with self.assertRaises(Busy):
            self.db.receive_native(self.scope, "wrong-route", "dev", "0" * 64, root=False)
        reply = self.reply()
        self.assertIsNone(self.reply())
        self.assertEqual(self.db.latest(self.scope), reply)
        self.assertIsNone(self.db.receive(self.other, "private-reply", "work"))
        self.assertNotIn(b"private-", self.path.read_bytes())

    def test_invalid_inputs(self):
        for role, route in (
            ("other", self.route),
            ("qa", "A" * 64),
            ("single", "g" * 64),
            ("dev", "a" * 63),
            ("research", "a" * 64 + "\n"),
        ):
            with self.assertRaises(ValueError):
                self.db.receive_native(self.scope, self.scope.root, role, route, root=True)
        with self.assertRaises(ValueError):
            self.reply(self.scope.root)
        with self.assertRaises(ValueError):
            self.db.receive_native(self.scope, "reply", "qa", self.route, root=True)
        with self.assertRaises(Busy):
            self.reply()
        self.assertIsNone(self.db.native_binding(self.scope))
        self.assertIsNotNone(self.start())

    def test_mutual_exclusion_and_workspace(self):
        self.start()
        with self.assertRaises(Busy):
            self.db.receive(self.scope, "mixed", "work")
        normal = self.db.receive(self.other, "normal", "work")
        self.assertIsNotNone(self.reply())
        with self.assertRaises(Busy):
            self.db.receive(replace(self.scope, root="third"), "normal2", "elsewhere")
        self.db.finish(normal.job_id, "UNKNOWN")
        with self.assertRaises(Busy):
            self.db.receive(self.other, "normal3", "work")
        self.assertIsNotNone(self.db.receive(self.other, "normal4", "elsewhere"))
        with self.assertRaises(Busy):
            self.db.receive_native(self.other, self.other.root, "qa", self.route, root=True)
        self.assertIsNone(self.db.native_binding(self.other))

    def test_no_execution(self):
        job = self.start().job_id
        planning = self.db.begin(job)
        args = ("run", "request", "code")
        with self.assertRaises(RuntimeError):
            self.db.issue(job, *args)
        self.assertFalse(self.db.decide(self.scope, job, "token", True, *args))
        with self.assertRaises(RuntimeError):
            self.db.advance(job)
        with self.assertRaises(RuntimeError):
            self.db.executed(job)
        with self.assertRaises(RuntimeError):
            self.db.submit(job, 1, "C-" + "a" * 24, 1, "B" + "a" * 63, "R" + "a" * 63)
        self.assertEqual(self.db.get(job), planning)
        self.assertEqual(self.db.artifacts(job), ())

    def test_budget_expiry_stop_and_recovery(self):
        job = self.start().job_id
        self.db.begin(job)
        self.db.reserve_call(job, role="dev", model="example", limit=1)
        self.db.finish_call(job, 1, "ok", (12, 34))
        with self.assertRaises(BudgetExceeded):
            self.db.reserve_call(job, role="dev", model="example", limit=1)
        count, history = self.db.call_history(job)
        self.assertEqual(count, 1)
        self.assertEqual(tuple(history[0])[-3:], ("ok", 12, 34))
        self.assertEqual(self.db.stop(self.reply().job_id).state, "CANCELLED")
        self.now += 900
        self.assertEqual(self.db.get(job).state, "EXPIRED")
        pending = self.reply("pending")
        self.db.recover()
        self.assertEqual(self.db.get(pending.job_id).state, "CANCELLED")
        self.assertIsNotNone(self.reply("after"))

    def test_concurrent_receipts(self):
        with ThreadPoolExecutor(4) as pool:
            roots = list(pool.map(lambda _: self.start(), range(4)))
            self.assertEqual(sum(job is not None for job in roots), 1)
            jobs = list(pool.map(self.reply, ["one", "two", "three", "four"]))
        self.assertEqual(len({job.job_id for job in jobs}), 4)

    def test_parallel_threads_and_delivery(self):
        first = self.start()
        second = self.db.receive_native(
            self.other, self.other.root, "single", self.route, root=True
        )
        self.assertEqual(self.db.latest(self.scope), first)
        self.assertEqual(self.db.latest(self.other), second)
        self.db.finish(first.job_id, "DONE")
        self.db.delivery(first.job_id, "reply", True)
        self.assertTrue(self.db.latest(self.scope).delivery_ok)
        self.assertIsNone(self.db.latest(self.other).delivery_ok)
        self.assertIsNotNone(self.reply())
        self.db.import_posts(self.scope.site, self.scope.owner, ["old"])
        self.assertIsNone(self.reply("old"))

    def test_legacy_jobs(self):
        normal = self.db.receive(self.scope, "legacy", "work")
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(
                "DROP TABLE IF EXISTS native_jobs; DROP TABLE IF EXISTS native_threads;"
            )
        self.db = Ledger(self.path, lambda: self.now)
        with self.assertRaises(Busy):
            self.db.receive(self.other, "blocked", "other")
        self.db.finish(normal.job_id, "DONE")
        with self.assertRaises(Busy):
            self.start()
        self.assertIsNone(self.db.native_binding(self.scope))
