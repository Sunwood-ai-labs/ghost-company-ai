"""Exercise the fixed pilot programs in the same containers used after approval."""

import os
import tempfile
import unittest
from pathlib import Path

from ghostco.host import PYTEST_IMAGE, Host
from tools.pilot import prepare


@unittest.skipUnless(os.getenv("GHOSTCO_TEST_PYTEST") == "1", "requires the pytest runtime image")
class ContainerPilotTests(unittest.IsolatedAsyncioTestCase):
    async def test_pytest_starting_conditions_in_the_real_runner(self):
        scenarios = (
            ("P-01", [], "DONE", ["3 passed"]),
            ("P-02", [], "FAILED", ["test_price", "99 == 100", "1 failed"]),
            ("P-03", ["tests/auth"], "DONE", ["2 passed"]),
            ("P-04", [], "FAILED", ["test_key", "KeyError", "test_type", "TypeError", "2 failed"]),
            ("P-05", [], "DONE", ["TEST_FLAG 未設定", "2 passed", "1 skipped"]),
            ("P-06", [], "FAILED", ["no tests ran"]),
            ("P-07", [], "FAILED", ["2 passed", "1 failed", "test_login"]),
            ("P-07", ["--lf", "--lfnf=none"], "FAILED", ["1 failed", "test_login"]),
            ("P-08", [], "FAILED", ["2 passed", "1 failed"]),
        )
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            host = Host(base / "state", image=PYTEST_IMAGE)
            self.addCleanup(host.close)
            for case, args, expected, evidence in scenarios:
                with self.subTest(case=case, selection=args):
                    work = base / case
                    if not work.exists():
                        prepare(case, work)
                        # Only this directory is mounted. Its private parent remains mode 0700.
                        work.chmod(0o777)
                        for item in work.rglob("*"):
                            item.chmod(0o755 if item.is_dir() else 0o644)
                    if case == "P-07" and not args:
                        # Keep the cache directories owned by the test runner for cleanup.
                        cache = work / ".pytest_cache/v/cache"
                        cache.mkdir(parents=True)
                        for parent in (cache, cache.parent, cache.parent.parent):
                            parent.chmod(0o777)
                    options = [] if case == "P-07" else ["-p", "no:cacheprovider"]
                    command = ["-q", "-rs", "--noconftest", *options, *args]
                    program = f"import pytest\nraise SystemExit(pytest.main({command!r}))"
                    request = host.prepare(work, program, case)
                    result = await host.execute(request, 30)
                    self.assertEqual(result.state, expected, result.output)
                    for fragment in evidence:
                        self.assertIn(fragment, result.output)
                    if case == "P-07" and args:
                        self.assertNotIn(" passed", result.output)
                    self.assertFalse((work / "result.txt").exists())
