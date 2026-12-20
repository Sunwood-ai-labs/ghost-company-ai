"""Negative controls and offline integration of both installed entry points."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import lab_upgrade_cli as cli


class UpgradeCliTests(unittest.TestCase):
    def test_conflict_rejects_leak_on_either_stream(self):
        for out, err in [("private", ""), ("", "private")]:
            with self.subTest(out=bool(out)), self.assertRaisesRegex(RuntimeError, "disclosure"):
                cli._conflict(
                    subprocess.CompletedProcess([], 2, out, "設定が競合" + err), ["private"]
                )

    def test_unrelated_failure_is_not_a_lock(self):
        with self.assertRaisesRegex(RuntimeError, "lock"):
            cli._locked(subprocess.CompletedProcess([], 2, "", "invalid argument"))

    def test_bad_policy_and_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "browser/work").mkdir(parents=True)
            state = home / "browser/work/state"
            state.write_bytes(b"profile")
            for key, value in [
                ("account", "other"),
                ("share", True),
                ("revision", "previous"),
                ("revision", None),
                ("state", "wrong"),
            ]:
                policy = {"account": "work", "share": False, "revision": "renewed"}
                if key == "state":
                    state.write_bytes(b"wrong")
                else:
                    policy[key] = value
                (home / "browser/work.json").write_text(json.dumps(policy))
                with self.subTest(key=key), self.assertRaisesRegex(RuntimeError, "profile"):
                    cli._profile(home)

    def test_duplicate_import_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            data = home / "data"
            data.mkdir()
            model = json.dumps({"base_url": cli.SETUP[2], "model": cli.SETUP[4]}).encode()
            (data / "model.json").write_bytes(model)
            rows = [
                {"site": cli.lab.SITE, "owner": cli.lab.OWNER, "post_id": post}
                for post in cli.lab.POSTS
            ]
            (data / "received.json").write_text(json.dumps(rows))
            with (
                patch.object(cli, "_profile"),
                patch("ghostco.ledger.Ledger.import_posts", side_effect=[2, 1]),
                self.assertRaisesRegex(RuntimeError, "reimport"),
            ):
                cli._verify(home, model, "invalid", "invalid")

    def test_real_upgrade(self):
        if not shutil.which("git") or not (cli.lab.ROOT / ".git").exists():
            self.skipTest("requires a Git checkout")
        status = subprocess.run(
            ["git", "show-ref", "--verify", "--quiet", cli.lab.TAG],
            check=False,
            cwd=cli.lab.ROOT,
            timeout=5,
        )
        if status.returncode == 1:
            self.skipTest("missing release tag")
        self.assertEqual(status.returncode, 0)
        result = cli.run()
        self.assertEqual(result["release"], cli.lab.COMMIT)
        self.assertEqual(result["conflicts"], 2)
        self.assertEqual(result["lock_rejections"], 1)
        self.assertTrue(result["interrupted"])
        self.assertTrue(result["repeat_rejected"])
        for key in ("migrated", "restored"):
            self.assertEqual(
                result[key],
                {
                    "imported": 2,
                    "reimported": 0,
                    "duplicates": 2,
                    "old_approval": False,
                    "profile": True,
                    "new_post": True,
                },
            )
