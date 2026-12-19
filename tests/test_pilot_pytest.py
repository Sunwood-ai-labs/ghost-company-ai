import importlib.util
import os
import unittest
from pathlib import PurePosixPath
from unittest.mock import patch

from tools.pilot_pytest import files, verify

CASES = tuple(f"P-{number:02}" for number in range(1, 9))


class PilotPytestTests(unittest.TestCase):
    def test_projects_are_independent_relative_text_files(self):
        for case in CASES:
            with self.subTest(case=case):
                project = files(case)
                self.assertTrue(project)
                for path, source in project.items():
                    self.assertTrue(path.startswith("tests/"))
                    self.assertNotIn("\\", path)
                    self.assertNotIn("..", PurePosixPath(path).parts)
                    self.assertEqual(source, source.encode("utf-8").decode("utf-8"))
                project.clear()
                self.assertTrue(files(case))

    def test_initial_state(self):
        self.assertEqual(files("P-06"), {"tests/.gitkeep": ""})
        self.assertEqual(set(files("P-07")), {"tests/test_session.py"})
        self.assertNotIn("result.txt", files("P-08"))

    def test_reject_unknown_case_before_execution(self):
        with patch("tools.pilot_pytest.subprocess.run") as run:
            for function in (files, verify):
                for invalid in ("P-00", "P-09", "../tests", "--version"):
                    with self.assertRaises(ValueError):
                        function(invalid)
            run.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest is not installed")
    def test_real_pytest_in_isolation(self):
        with patch.dict(
            os.environ,
            TEST_FLAG="1",
            PYTEST_ADDOPTS="--bad-option",
            PYTEST_PLUGINS="nonexistent_plugin",
        ):
            for case in CASES:
                with self.subTest(case=case):
                    self.assertIsNone(verify(case))
