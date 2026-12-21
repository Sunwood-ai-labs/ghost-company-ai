"""Offline grammar tests. No official checkout, credentials or running host required."""

import argparse
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import lab_native_commands as lab


class NativeCommandsTest(unittest.TestCase):
    def test_csv_classification_and_drift(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "commands.csv"
            path.write_text(
                "name,notes\nghost say,a\nagent say,b\nagent say,c\nagent lost,d\n",
                encoding="utf-8-sig",
            )
            names = lab.read_names(path)
        report = lab.compare(names, {"ghost say", "agent say", "usage"})
        self.assertEqual(report["rows"], 4)
        self.assertEqual(report["operations"], 1)
        self.assertEqual(report["aliases"], 2)
        self.assertEqual(report["verified_rows"], 2)
        self.assertEqual(report["duplicates"], ["agent say"])
        self.assertEqual(report["orphan_aliases"], ["agent lost"])
        self.assertEqual(report["unverified"], ["agent lost"])
        self.assertEqual(report["missing_from_csv"], ["usage"])

    def test_only_known_discrepancies_allowed(self):
        report = {
            "verified_operations": 92,
            "verified_aliases": 38,
            "duplicates": [],
            "orphan_aliases": [],
            "missing_from_csv": [],
            "unverified": ["agent status", "ghost status"],
        }
        self.assertTrue(lab.matches_release(report))
        for key, bad in (
            ("unverified", ["ghost typo"]),
            ("duplicates", ["usage"]),
            ("missing_from_csv", ["ghost say"]),
            ("verified_aliases", 39),
        ):
            self.assertFalse(lab.matches_release({**report, key: bad}))

    def test_capture_stops_before_dispatch(self):
        for method in ("parse_args", "parse_known_args"):

            def entry(words, method=method):
                parser = argparse.ArgumentParser()
                getattr(parser, method)(words)
                self.fail("dispatch reached")

            parser, words = lab.capture(entry, ["--help"])
            self.assertEqual(words, ["--help"])
            self.assertEqual(lab.probe("usage", parser), {"usage": "help"})

    def test_choices_are_parsed_and_scoped(self):
        for group in ("agent", "ghost", "cdl"):
            parser = argparse.ArgumentParser()
            child = parser.add_subparsers(dest="command").add_parser("import")
            if group == "cdl":
                child.add_argument("file")
            else:
                child.add_argument("kind", choices=["hermes", "openclaw"])
            result = lab.probe(group, parser)
            self.assertEqual(result[f"{group} import"], "help")
            if group == "cdl":
                self.assertEqual(len(result), 1)
            else:
                self.assertEqual(result[f"{group} import hermes"], "choice")
                self.assertEqual(result[f"{group} import openclaw"], "choice")

    def test_parent_help_does_not_prove_a_child(self):
        parser = argparse.ArgumentParser()
        child = parser.add_subparsers(dest="command").add_parser("add")
        with self.assertRaises(ValueError):
            lab.check_help(parser, child, [])


if __name__ == "__main__":
    unittest.main()
