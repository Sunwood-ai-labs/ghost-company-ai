import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier

from ghostco.ledger import BudgetExceeded, Busy, Ledger, Scope


class LedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "ledger.db"
        self.now = 1000
        self.db = Ledger(self.path, lambda: self.now)
        self.scope = Scope("site", "owner", "dm", "root")
        self.workspace = "/private/project"
        self.args = ("run", "req", "print('秘密')", "Dev:B17:P04")

    def start(self, post="post"):
        job = self.db.receive(self.scope, post, self.workspace)
        self.db.begin(job.job_id)
        return job.job_id

    def test_duplicate_busy_and_legacy(self):
        self.db.import_posts("site", "owner", ["old", "old"])
        self.assertIsNone(self.db.receive(self.scope, "old", self.workspace))
        job = self.start()
        self.assertIsNone(self.db.receive(replace(self.scope, root="other"), "post", "x"))
        with self.assertRaises(Busy):
            self.db.receive(self.scope, "busy", "other")
        self.db.finish(job, "DONE")
        self.assertIsNone(self.db.receive(self.scope, "busy", "other"))

    def test_race(self):
        job = self.start()
        token = self.db.issue(job, *self.args)
        barrier = Barrier(2, timeout=5)

        def vote(approve):
            barrier.wait()
            return self.db.decide(self.scope, job, token, approve, *self.args)

        with ThreadPoolExecutor(2) as pool:
            answers = list(pool.map(vote, [True, False]))
        self.assertEqual(sum(answers), 1)
        self.assertEqual(self.db.get(job).state, "RUNNING" if answers[0] else "PLANNING")
        self.assertFalse(self.db.decide(self.scope, job, token, True, *self.args))

    def test_binding_and_storage(self):
        job = self.start()
        token = self.db.issue(job, *self.args)
        for key in ("site", "owner", "channel", "root"):
            other = replace(self.scope, **{key: "x"})
            self.assertIsNone(self.db.latest(other))
            self.assertFalse(self.db.decide(other, job, token, True, *self.args))
        args = [job, token, True, *self.args]
        for i in (0, 1, 3, 4, 5, 6):
            changed = args.copy()
            changed[i] += "x"
            self.assertFalse(self.db.decide(self.scope, *changed))
        self.assertTrue(self.db.decide(self.scope, job, token, False, *self.args))
        for value in (token, self.workspace, *self.args[2:]):
            self.assertNotIn(value.encode(), self.path.read_bytes())

    def test_deadlines(self):
        for offset, elapsed in [(0, 299), (0, 300), (780, 120)]:
            job = self.start(str(elapsed))
            self.now += offset
            token = self.db.issue(job, *self.args)
            self.now += elapsed
            ok = self.db.decide(self.scope, job, token, True, *self.args)
            self.assertEqual(ok, elapsed == 299)
            if ok:
                self.now += 5
                self.assertEqual(self.db.get(job).state, "RUNNING")
                self.db.executed(job)
                self.db.finish(job, "DONE")
            else:
                self.assertEqual(self.db.get(job).state, "EXPIRED")

    def test_recovery(self):
        job = self.start()
        token = self.db.issue(job, *self.args)
        db = Ledger(self.path, lambda: self.now)
        db.recover()
        self.assertFalse(db.decide(self.scope, job, token, True, *self.args))
        job = self.start("second")
        token = db.issue(job, *self.args)
        self.assertTrue(db.decide(self.scope, job, token, True, *self.args))
        db.recover()
        self.assertEqual(db.get(job).state, "UNKNOWN")
        self.assertIsNone(db.receive(self.scope, "second", self.workspace))
        with self.assertRaises(Busy):
            db.receive(self.scope, "new", self.workspace)
        self.assertFalse(db.reconcile(job, "wrong", "DONE"))
        self.assertTrue(db.reconcile(job, "run", "DONE"))
        db.delivery(job, "result", False)
        db.recover()
        result = db.latest(self.scope)
        self.assertEqual(result.state, "DONE")
        self.assertIs(result.delivery_ok, False)

    def test_stop(self):
        job = self.start()
        token = self.db.issue(job, *self.args)
        self.assertEqual(self.db.stop(job).state, "CANCELLED")
        self.assertFalse(self.db.decide(self.scope, job, token, True, *self.args))
        job = self.start("second")
        token = self.db.issue(job, *self.args)
        self.db.decide(self.scope, job, token, True, *self.args)
        self.assertEqual(self.db.stop(job).state, "UNKNOWN")

    def test_budgets(self):
        job = self.start()
        for i in range(24):
            self.db.reserve_call(job)
            if i in (2, 5, 8, 11):
                self.db.advance(job)
        with self.assertRaises(BudgetExceeded):
            self.db.reserve_call(job)
        with self.assertRaises(BudgetExceeded):
            self.db.advance(job)
        result = self.db.get(job)
        self.assertEqual((result.calls, result.step), (24, 5))
        self.now += 900
        self.assertEqual(self.db.get(job).state, "EXPIRED")

    def test_crash_after_append(self):
        import subprocess
        import sys

        script = """
import os, sys
from pathlib import Path
from ghostco.ledger import Ledger, Scope
path = Path(sys.argv[1])
db = Ledger(path, lambda: 1000)
scope = Scope('site', 'owner', 'dm', 'root')
job = db.receive(scope, 'post', sys.argv[2])
if job is None:
    sys.exit(0)
db.begin(job.job_id)
token = db.issue(job.job_id, 'run', 'request', 'append()')
if not db.decide(scope, job.job_id, token, True, 'run', 'request', 'append()'):
    sys.exit(2)
with path.with_suffix('.txt').open('a') as output:
    output.write('once')
os._exit(17)
"""
        cmd = [sys.executable, "-c", script, str(self.path), self.workspace]
        self.assertEqual(subprocess.run(cmd, timeout=5, check=False).returncode, 17)
        self.db.recover()
        self.assertEqual(self.db.latest(self.scope).state, "UNKNOWN")
        self.assertEqual(subprocess.run(cmd, timeout=5, check=False).returncode, 0)
        self.assertEqual(self.path.with_suffix(".txt").read_text(), "once")

    def test_binding_submissions_atomically(self):
        job = self.start()
        meta = ("C-" + "1" * 24, 3, "B" + "2" * 63)
        first, patch, qa = [kind + "a" * 63 for kind in "RPT"]
        self.assertEqual(self.db.submit(job, 1, *meta, first).step, 2)
        for args in ((1, *meta, first), (2, meta[0], 4, meta[2], patch), (2, *meta, qa)):
            with self.assertRaises(ValueError):
                self.db.submit(job, *args)
        self.assertEqual(self.db.artifacts(job), (first,))
        self.assertEqual(self.db.get(job).step, 2)
        self.db.submit(job, 2, *meta, patch)
        self.db.submit(job, 3, *meta, qa, final=True)
        self.assertEqual(self.db.finish(job, "DONE").step, 3)
        restarted = Ledger(self.path, lambda: self.now)
        self.assertEqual(restarted.artifacts(job), (first, patch, qa))
