import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from test_office_router import fixture
from test_team import ROSTER

from ghostco import decisions
from ghostco.ledger import Ledger, Scope
from ghostco.review import review
from ghostco.team import TeamCase


class DecisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.roster = self.home / "roster.json"
        self.roster.write_text(json.dumps(ROSTER))
        self.ledger = Ledger(self.home / "data/ledger.sqlite3")
        self.scope = Scope("site", "owner", "dm", "root")
        self.args = self.ledger, self.home, self.scope
        self.repo, _, _ = fixture(self.home)
        self.start("one")

    def start(self, post):
        job = self.ledger.receive(self.scope, post, str(self.repo))
        self.job = job.job_id
        self.ledger.begin(self.job)
        self.case = TeamCase(
            self.home / "cases", self.repo, self.roster, "C-" + self.job[:24], self.job, ("UNIT",)
        )

    def submit(self, final=False):
        case = self.case
        self.ledger.submit(
            self.job,
            case.step,
            case.case_id,
            case.roster.roster_rev,
            case.base_ref,
            case.artifact_ref,
            final=final,
        )

    def patch(self, content="first"):
        if not self.case.step:
            self.case.research("調査", ["UNIT"])
            self.submit()
        (self.case.dev_workspace() / "decision-example.txt").write_text(content)
        ref = self.case.submit_patch("修正", ["UNIT"])
        self.submit()
        return ref

    def qa(self, passed, final=True):
        self.case.qa_workspace()
        self.case.verify()
        ref = self.case.record_qa(passed, "検査")
        self.submit(final)
        return ref

    def reject(self, ref):
        self.assertRaises(ValueError, decisions.inspect_patch, *self.args)
        self.assertRaises(ValueError, decisions.decide, *self.args, ref, "adopt")
        self.assertEqual(decisions.decision(self.ledger, self.scope), "")

    def test_persistent_idempotent_choice_and_new_job(self):
        ref = self.patch()
        self.qa(True)
        done = self.ledger.finish(self.job, "DONE")
        expected = review(self.home, self.job, ref, require_submitted=True)
        self.assertEqual(decisions.inspect_patch(*self.args), (ref, expected))
        for invalid in ("", "ADOPT", "apply", "adopt "):
            self.assertRaises(ValueError, decisions.decide, *self.args, ref, invalid)
        self.assertRaises(ValueError, decisions.decide, *self.args, ref[:-1], "adopt")
        self.assertEqual(decisions.decide(*self.args, ref, "adopt"), "adopt")
        reopened = Ledger(self.ledger.path)
        self.assertEqual(decisions.decide(reopened, self.home, self.scope, ref, "adopt"), "adopt")
        self.assertRaises(ValueError, decisions.decide, *self.args, ref, "revise")
        self.assertEqual(decisions.decision(reopened, self.scope), "adopt")
        self.assertEqual(reopened.get(self.job), done)
        for key in ("site", "owner", "channel", "root"):
            other = replace(self.scope, **{key: "other"})
            self.assertEqual(decisions.decision(reopened, other), "")
            self.assertRaises(
                ValueError, decisions.decide, reopened, self.home, other, ref, "adopt"
            )
        self.start("two")
        self.reject(ref)
        new = self.patch()
        self.qa(True)
        self.ledger.finish(self.job, "DONE")
        self.assertRaises(ValueError, decisions.decide, *self.args, ref, "adopt")
        self.assertEqual(decisions.decide(*self.args, new, "decline"), "decline")

    def test_only_revised_patch(self):
        old = self.patch()
        self.qa(False, final=False)
        ref = self.patch("second")
        self.qa(True)
        self.ledger.finish(self.job, "DONE")
        self.assertEqual(decisions.inspect_patch(*self.args)[0], ref)
        self.assertRaises(ValueError, decisions.decide, *self.args, old, "adopt")
        self.assertEqual(decisions.decide(*self.args, ref, "revise"), "revise")
        self.assertEqual(decisions.decision(self.ledger, self.scope), "revise")

    def test_recheck_after_inspection(self):
        ref = self.patch()
        qa = self.qa(True)
        self.reject(ref)
        self.ledger.finish(self.job, "DONE")
        self.assertEqual(decisions.inspect_patch(*self.args)[0], ref)
        path = self.case.directory / (qa + ".json")
        path.write_bytes(path.read_bytes() + b" ")
        self.reject(ref)

    def test_review_holds_write_lock_and_requires_matching_home(self):
        ref = self.patch()
        self.qa(True)
        self.ledger.finish(self.job, "DONE")
        other = Ledger(self.home / "other.sqlite3")
        self.assertRaises(ValueError, decisions.decide, other, self.home, self.scope, ref, "adopt")
        self.assertRaises(
            ValueError, decisions.decide, self.ledger, self.home / "other", self.scope, ref, "adopt"
        )

        def locked_review(*args, **kwargs):
            with (
                closing(sqlite3.connect(self.ledger.path, timeout=0)) as competitor,
                self.assertRaisesRegex(sqlite3.OperationalError, "locked"),
            ):
                competitor.execute("BEGIN IMMEDIATE")
            return review(*args, **kwargs)

        with patch.object(decisions, "review", side_effect=locked_review) as checked:
            self.assertEqual(decisions.decide(*self.args, ref, "adopt"), "adopt")
            checked.assert_called_once_with(
                self.home.resolve(), self.job, ref, require_submitted=True
            )

    def test_failed_qa_despite_done(self):
        ref = self.patch()
        self.qa(False)
        self.ledger.finish(self.job, "DONE")
        self.reject(ref)

    def test_no_dev_or_missing_qa(self):
        self.case.baseline_workspace()
        self.ledger.finish(self.job, "DONE")
        self.reject("P" + "0" * 63)
        self.start("research")
        self.case.research("調査", ["UNIT"])
        self.submit()
        self.ledger.finish(self.job, "DONE")
        self.reject("P" + "0" * 63)
        self.start("no-qa")
        ref = self.patch()
        self.ledger.finish(self.job, "DONE")
        self.reject(ref)

    def ready(self):
        ref = self.patch()
        qa = self.qa(True)
        self.ledger.finish(self.job, "DONE")
        return ref, qa

    def test_ticket_reopen_and_full_reference(self):
        ref, _ = self.ready()
        issued = decisions.review_ticket(*self.args)
        self.assertEqual(issued[:2], decisions.inspect_patch(*self.args))
        ticket = issued[2]
        self.assertRegex(ticket, r"^R-[0-9A-F]{4}-[0-9A-F]{4}$")
        args = Ledger(self.ledger.path), self.home, self.scope
        self.assertEqual(decisions.review_ticket(*args), issued)
        self.assertEqual(decisions.record_choice(*args, ticket, "adopt"), ("adopt", ref))
        self.assertEqual(decisions.record_choice(*args, ref, "adopt"), ("adopt", ref))
        self.assertRaises(ValueError, decisions.record_choice, *args, ticket, "revise")
        self.assertEqual(decisions.decision(self.ledger, self.scope), "adopt")

    def test_ticket_wrong_target(self):
        ref, _ = self.ready()
        ticket = decisions.review_ticket(*self.args)[2]
        other = "R-FFFF-FFFF" if ticket != "R-FFFF-FFFF" else "R-0000-0000"
        for candidate in (ticket[:-1], ticket.lower(), other, ref[:8], ref[:-1], ticket + " "):
            with self.assertRaisesRegex(ValueError, "^最新の提出版を指定してください。$"):
                decisions.record_choice(*self.args, candidate, "decline")
        for key in ("site", "owner", "channel", "root"):
            scope = replace(self.scope, **{key: "other"})
            with self.assertRaisesRegex(ValueError, "^最新の提出版を指定してください。$"):
                decisions.record_choice(self.ledger, self.home, scope, ticket, "decline")
        self.assertEqual(decisions.decision(self.ledger, self.scope), "")
        self.start("two")
        self.ready()
        with self.assertRaisesRegex(ValueError, "^最新の提出版を指定してください。$"):
            decisions.record_choice(*self.args, ticket, "decline")
        self.assertEqual(decisions.decision(self.ledger, self.scope), "")

    def test_ticket_rechecks_qa_evidence(self):
        _, qa = self.ready()
        ticket = decisions.review_ticket(*self.args)[2]
        path = self.case.directory / (qa + ".json")
        path.write_bytes(path.read_bytes() + b" ")
        self.assertRaises(ValueError, decisions.record_choice, *self.args, ticket, "adopt")
        self.assertRaises(ValueError, decisions.review_ticket, *self.args)
        self.assertEqual(decisions.decision(self.ledger, self.scope), "")

    def test_ticket_collision_never_reassigns(self):
        self.ready()
        with patch.object(decisions.secrets, "token_hex", return_value="abcd1234"):
            ticket = decisions.review_ticket(*self.args)[2]
        self.assertEqual(ticket, "R-ABCD-1234")
        self.start("two")
        ref, _ = self.ready()
        with patch.object(decisions.secrets, "token_hex", return_value="abcd1234") as generate:
            self.assertRaises(ValueError, decisions.review_ticket, *self.args)
            self.assertEqual(generate.call_count, 8)
        with patch.object(decisions.secrets, "token_hex", side_effect=["abcd1234", "1234abcd"]):
            new = decisions.review_ticket(*self.args)[2]
        self.assertNotEqual(new, ticket)
        self.assertRaises(ValueError, decisions.record_choice, *self.args, ticket, "adopt")
        self.assertEqual(decisions.record_choice(*self.args, new, "revise"), ("revise", ref))

    def test_ticket_requires_matching_qa_reference(self):
        self.ready()
        ticket = decisions.review_ticket(*self.args)[2]
        with self.ledger._tx() as (db, _):
            db.execute(
                "UPDATE review_tickets SET qa_ref=? WHERE ticket=?", ("T" + "0" * 63, ticket)
            )
        with self.assertRaisesRegex(ValueError, "^最新の提出版を指定してください。$"):
            decisions.record_choice(*self.args, ticket, "decline")
        self.assertEqual(decisions.decision(self.ledger, self.scope), "")
