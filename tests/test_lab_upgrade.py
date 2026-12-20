"""Offline checks for the pinned release upgrade exercise."""

import shutil
import subprocess
import unittest
from unittest.mock import patch

from tools import lab_upgrade as lab


class UpgradeTests(unittest.TestCase):
    def test_release_upgrade(self):
        if not shutil.which("git") or not (lab.ROOT / ".git").exists():
            self.skipTest("release exercise requires a Git checkout")
        result = subprocess.run(
            ["git", "show-ref", "--verify", "--quiet", lab.TAG],
            check=False,
            cwd=lab.ROOT,
            timeout=5,
        )
        if result.returncode == 1:
            self.skipTest("v0.1.0 unavailable in shallow checkout")
        self.assertEqual(result.returncode, 0)
        report = lab.run()
        self.assertEqual(report["release"], lab.COMMIT)
        self.assertEqual(report["ledger_sha256"], lab.SHA256)
        self.assertEqual(report["exported"], 2)
        for name in ("migrated", "restored"):
            self.assertEqual(
                report[name], {"duplicates": 2, "old_approval": False, "new_post": True}
            )

    def test_missing_receipt(self):
        with self.assertRaisesRegex(ValueError, "receipt mismatch"):
            lab._match([], lab.POSTS)

    def test_unknown_receipt(self):
        with self.assertRaisesRegex(ValueError, "receipt mismatch"):
            lab._match([bytes(32), bytes([1]) * 32], lab.POSTS)

    def test_moved_tag(self):
        with (
            patch.object(subprocess, "check_output", return_value=b"other"),
            self.assertRaisesRegex(ValueError, "unexpected v0.1.0 commit"),
        ):
            lab._release()

    def test_changed_module(self):
        with (
            patch.object(subprocess, "check_output", side_effect=[lab.COMMIT.encode(), b"bad"]),
            self.assertRaisesRegex(ValueError, "unexpected v0.1.0 ledger"),
        ):
            lab._release()
