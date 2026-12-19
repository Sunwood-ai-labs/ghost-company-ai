import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_team import ROSTER

from ghostco.ledger import Ledger, Scope
from ghostco.review import review
from ghostco.team import TeamCase, _canonical


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        roster = self.home / "roster.json"
        roster.write_text(json.dumps(ROSTER))
        repo = self.home / "repo"
        repo.mkdir()
        self.source = repo / "app.py"
        self.source.write_bytes(b"before\n")
        (repo / "obsolete").write_bytes(b"remove")
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "base"]):
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@example.invalid",
                    "-c",
                    "commit.gpgsign=false",
                    *args,
                ],
                cwd=repo,
                check=True,
                timeout=5,
            )
        self.case = TeamCase(self.home / "cases", repo, roster, "C", "J", ("UNIT",))
        self.case.research("調査", ["UNIT"])
        work = self.case.dev_workspace()
        (work / "app.py").write_bytes(b"after\x1b[31m\n")
        (work / "obsolete").unlink()
        (work / "image").write_bytes(b"\0hidden")
        self.patch = self.case.submit_patch("変更", ["UNIT"])

    def qa(self, passed):
        self.case.qa_workspace()
        self.case.verify()
        return self.case.record_qa(passed, "結果")

    def test_read_only_diff(self):
        self.assertIn("未実施", review(self.home, "J", self.patch))
        result = self.qa(True)
        text = review(self.home, "J", self.patch)
        for expected in (
            "合格",
            result,
            self.patch,
            "app.py",
            "-before",
            "+after",
            "バイナリ",
            "image",
            "obsolete",
            "-remove",
            "@@",
        ):
            self.assertIn(expected, text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("hidden", text)
        self.assertEqual(self.source.read_bytes(), b"before\n")
        self.case.verify()

    def test_rework(self):
        self.qa(False)
        self.assertIn("不合格", review(self.home, "J", self.patch))
        (self.case.dev_workspace() / "app.py").write_bytes(b"x" * 100000)
        new = self.case.submit_patch("再提出", ["UNIT"])
        self.assertRaises(ValueError, review, self.home, "J", self.patch)
        text = review(self.home, "J", new)
        self.assertIn("未実施", text)
        self.assertIn("省略", text)
        self.assertLess(len(text), 40000)
        self.qa(True)
        self.assertIn("合格", review(self.home, "J", new))

    def test_wrong_job_and_tamper(self):
        self.assertRaises(ValueError, review, self.home, "other", self.patch)
        self.assertRaises(ValueError, review, self.home, "J", "../" + self.patch)
        path = self.case.directory / (self.case.base_ref + ".json")
        path.write_bytes(path.read_bytes() + b" ")
        self.assertRaises(ValueError, review, self.home, "J", self.patch)

    def test_invalid_qa_chain(self):
        path = self.case.directory / (self.qa(True) + ".json")
        original = json.loads(path.read_bytes())
        for field, value in (
            ("case_id", "other"),
            ("step", 5),
            ("patch_ref", "P" + "0" * 63),
            ("previous", self.case.base_ref),
            ("checks", []),
        ):
            record = json.loads(path.read_bytes())
            (record if field in record else record["payload"])[field] = value
            raw = _canonical(record)
            fake = path.with_name("T" + hashlib.sha256(raw).hexdigest()[:63] + ".json")
            fake.write_bytes(raw)
            path.unlink()
            self.assertRaises(ValueError, review, self.home, "J", self.patch)
            fake.unlink()
            path.write_bytes(_canonical(original))

    def test_duplicate_step(self):
        path = self.case.directory / (self.patch + ".json")
        record = json.loads(path.read_bytes())
        record["payload"]["summary"] = "別の版"
        raw = _canonical(record)
        other = "P" + hashlib.sha256(raw).hexdigest()[:63]
        path.with_name(other + ".json").write_bytes(raw)
        for ref in (self.patch, other):
            self.assertRaises(ValueError, review, self.home, "J", ref)

    def test_cli_matches_all_submissions_without_expiring_the_job(self):
        ledger_path = self.home / "data/ledger.sqlite3"
        ledger = Ledger(ledger_path, clock=lambda: 1000)
        scope = Scope("site", "owner", "dm", "root")
        job = ledger.receive(scope, "post", str(self.home / "repo")).job_id
        ledger.begin(job)
        case = TeamCase(
            self.home / "cases",
            self.home / "repo",
            self.home / "roster.json",
            "C-" + "a" * 24,
            job,
            ("UNIT",),
        )

        def submit():
            ledger.submit(
                job,
                case.step,
                case.case_id,
                case.roster.roster_rev,
                case.base_ref,
                case.artifact_ref,
                final=case.step == 3,
            )

        def cli():
            before = ledger_path.read_bytes()
            env = {
                k: v for k, v in os.environ.items() if k not in {"NEKOSHIFT_HOME", "GHOSTCO_HOME"}
            }
            run = subprocess.run(
                [sys.executable, "-m", "ghostco", "review", "J-" + job, patch],
                check=False,
                capture_output=True,
                env={**env, "GHOSTCO_HOME": str(self.home), "PYTHONUTF8": "1"},
                encoding="utf-8",
                timeout=8,
            )
            self.assertEqual(before, ledger_path.read_bytes(), "review changed the ledger")
            return run

        case.research("調査", ["UNIT"])
        submit()
        (case.dev_workspace() / "app.py").write_bytes(b"proposed\n")
        patch = case.submit_patch("修正", ["UNIT"])
        self.assertEqual(cli().returncode, 2)
        submit()
        self.assertIn("+proposed", cli().stdout)
        case.qa_workspace()
        case.verify()
        result = case.record_qa(True, "確認")
        self.assertEqual(cli().returncode, 2)
        submit()
        run = cli()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("合格 " + result, run.stdout)
        self.assertEqual(ledger.get(job).state, "PLANNING")
