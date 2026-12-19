import unittest
from pathlib import PurePosixPath
from unittest.mock import patch

from tools import pilot_fixes


class PilotFixTests(unittest.TestCase):
    def test_initial_conditions(self):
        for number in range(9, 15):
            case = f"P-{number:02}"
            with self.subTest(case=case):
                self.assertIsNone(pilot_fixes.verify(case))

    def test_fresh_relative_text_files(self):
        for number in range(9, 15):
            case = f"P-{number:02}"
            project = pilot_fixes.files(case)
            for name, text in project.items():
                path = PurePosixPath(name)
                self.assertFalse(path.is_absolute())
                self.assertNotIn("..", path.parts)
                self.assertNotIn("\\", name)
                self.assertEqual(text.encode("utf-8").decode("utf-8"), text)
            project.clear()
            self.assertTrue(pilot_fixes.files(case))

    def test_unknown_case(self):
        for function in (pilot_fixes.files, pilot_fixes.verify):
            with self.assertRaises(ValueError):
                function("../P-09")

    def test_unrelated_failure_is_rejected(self):
        with (
            patch.object(pilot_fixes, "_run", return_value="ImportError"),
            self.assertRaises(RuntimeError),
        ):
            pilot_fixes.verify("P-12")

    def test_no_regression_test_supplied(self):
        project = pilot_fixes.files("P-14")
        self.assertEqual(set(project), {"before/labels.py", "after/labels.py", "issue.md"})
        self.assertNotEqual(project["before/labels.py"], project["after/labels.py"])
