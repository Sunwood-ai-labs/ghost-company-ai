import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from ghostco.team import Roster, TeamCase

ROSTER = {
    "roster_rev": 3,
    "project_id": "login-demo",
    "max_active_jobs": 1,
    "job_limits": {
        "seconds_including_approval": 900,
        "primary_model_calls": 24,
        "steps": 5,
        "rework_cycles": 1,
        "approval_ttl_seconds": 300,
    },
    "employees": [
        {
            "id": "Research",
            "role": "research",
            "enabled": True,
            "environment_id": "research-vm",
            "profile_id": "work",
            "allowed_actions": ["read_registered_report", "submit_findings"],
        },
        {
            "id": "Dev",
            "role": "development",
            "enabled": True,
            "environment_id": "development-vm",
            "allowed_actions": ["read_findings", "edit_private_copy_on_approval", "submit_patch"],
        },
        {
            "id": "QA",
            "role": "quality",
            "enabled": True,
            "environment_id": "quality-vm",
            "allowed_actions": ["verify_patch_ref", "run_tests_on_approval", "submit_test_result"],
        },
    ],
}


class TeamTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.repo = self.home / "repo"
        self.repo.mkdir()
        self.path = self.home / "roster.json"
        self.path.write_text(json.dumps(ROSTER), encoding="utf8")
        self.config = json.loads(self.path.read_bytes())
        self.git("init", "-q")
        for name in ("app.py", ".env", "credentials.json"):
            (self.repo / name).write_bytes(b"original")
        self.git("add", "-f", ".")
        self.git("commit", "-qm", "fixture")
        (self.repo / "app.py").write_text("dirty")
        (self.repo / "private").write_text("private")

    def git(self, *args):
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
            cwd=self.repo,
            check=True,
            timeout=5,
        )

    def case(self, name="C"):
        return TeamCase(self.home, self.repo, self.path, name, "J", ("EMAIL",))

    def test_roster(self):
        roster = Roster.load(self.path)
        self.assertEqual(roster.employee("research").profile_id, "work")
        self.assertRaises(ValueError, roster.employee, "other")
        for change in (
            {"enabled": False},
            {"environment_id": "quality-vm"},
            {"role": "quality"},
            {"allowed_actions": ["publish"]},
            {"extra": 1},
        ):
            config = json.loads(json.dumps(self.config))
            config["employees"][1].update(change)
            self.path.write_text(json.dumps(config))
            self.assertRaises(ValueError, Roster.load, self.path)
        self.config["roster_rev"] += 1
        self.path.write_text(json.dumps(self.config))
        self.assertRaises(ValueError, roster.employee, "Dev")

    def test_ambiguous_or_unknown_role_never_echoes_input(self):
        for value in ("Dev", "private-environment"):
            config = json.loads(json.dumps(self.config))
            config["employees"][2]["id"] = value
            self.path.write_text(json.dumps(config))
            with self.assertRaises(ValueError) as error:
                Roster.load(self.path)
            self.assertIn("社員名簿", str(error.exception))
            self.assertNotIn("private-environment", str(error.exception))

    def test_version(self):
        case = self.case()
        case.research("再現", ["EMAIL"])
        dev = case.dev_workspace()
        self.assertEqual(list(dev.iterdir()), [dev / "app.py"])
        self.assertEqual((dev / "app.py").read_bytes(), b"original")
        (dev / "app.py").unlink()
        (dev / "new").write_bytes(b"fixed")
        patch = case.submit_patch("修正", ["EMAIL"])
        (dev / "new").write_bytes(b"late edit")
        qa = case.qa_workspace()
        self.assertFalse((qa / "app.py").exists())
        self.assertEqual((qa / "new").read_bytes(), b"fixed")
        case.verify()
        (qa / "new").write_bytes(b"tampered")
        self.assertRaises(ValueError, case.verify)
        self.assertRaises(ValueError, case.record_qa, True, "ok")
        self.assertEqual(case.artifact_ref, patch)
        self.assertEqual((self.repo / "app.py").read_text(), "dirty")

    def test_scope(self):
        case = self.case()
        for bad in (
            "Cookie: sid=x",
            "承認番号 123456",
            "<html>page",
            "raw page",
            "run: rm",
            "token=abc",
        ):
            self.assertRaises(ValueError, case.research, bad, ["EMAIL"])
        self.assertRaises(ValueError, case.research, "ok", ["UNKNOWN"])
        case.research("再現", ["EMAIL"])
        packet = case.handoff()
        case.validate_handoff(packet)
        other = self.case("D")
        other.research("再現", ["EMAIL"])
        self.assertRaises(ValueError, other.validate_handoff, packet)
        for change in ({"step": True}, {"to": "QA"}, {"approval": "x"}, {"summary": "変更"}):
            self.assertRaises(ValueError, case.validate_handoff, packet | change)
        (case.dev_workspace() / "app.py").write_text("edit")
        case.submit_patch("修正", ["EMAIL"])
        self.assertRaises(ValueError, case.validate_handoff, packet)
        self.config["roster_rev"] += 1
        self.path.write_text(json.dumps(self.config))
        self.assertRaises(ValueError, case.qa_workspace)

    def test_rework(self):
        case = self.case()
        case.research("再現", ["EMAIL"])
        patches = set()
        for i in (1, 2):
            dev = case.dev_workspace()
            (dev / "app.py").write_text(str(i))
            patches.add(case.submit_patch("修正", ["EMAIL"]))
            qa = case.qa_workspace()
            self.assertEqual((qa / "app.py").read_text(), str(i))
            case.verify()
            case.record_qa(False, "未解決")
        self.assertEqual(len(patches), 2)
        self.assertEqual(case.step, 5)
        self.assertRaises(ValueError, case.dev_workspace)
        self.assertRaises(ValueError, case.handoff)

    def test_sealed_record(self):
        case = self.case()
        ref = case.research("再現", ["EMAIL"])
        (case.directory / (ref + ".json")).write_bytes(b"{}")
        self.assertRaises(ValueError, case.dev_workspace)

    def test_pass_closes_and_binds_patch(self):
        case = self.case()
        case.research("調査", ["EMAIL"])
        dev = case.dev_workspace()
        (dev / "app.py").write_bytes(b"fixed")
        patch = case.submit_patch("修正", ["EMAIL"])
        case.qa_workspace()
        self.assertRaises(ValueError, case.record_qa, True, "合格")
        case.verify()
        test = case.record_qa(True, "合格")
        record = json.loads((case.directory / (test + ".json")).read_bytes())
        self.assertEqual(record["payload"]["patch_ref"], patch)
        self.assertRaises(ValueError, case.dev_workspace)
        self.assertRaises(ValueError, case.record_qa, False, "再判定")

    def test_unsafe_patch(self):
        case = self.case()
        case.research("調査", ["EMAIL"])
        dev = case.dev_workspace()
        (dev / "app.py").write_bytes(b"API_KEY=private")
        self.assertRaises(ValueError, case.submit_patch, "修正", ["EMAIL"])
        (dev / "app.py").unlink()
        os.link(self.repo / "private", dev / "linked")
        self.assertRaises(ValueError, case.submit_patch, "修正", ["EMAIL"])
