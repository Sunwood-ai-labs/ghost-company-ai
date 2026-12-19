import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from tools.pilot import CASES, TEMPLATE, main, prepare


class PilotToolTests(unittest.TestCase):
    def test_fresh_inputs_match_all_cases_without_grading(self):
        raw = TEMPLATE.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            for case, module in CASES.items():
                with self.subTest(case=case):
                    target = Path(tmp).resolve() / case
                    prepare(case, target)
                    expected = module.files(case)
                    self.assertEqual(
                        {
                            p.relative_to(target).as_posix(): p.read_text(encoding="utf-8")
                            for p in target.rglob("*")
                            if p.is_file()
                        },
                        expected,
                    )
        self.assertEqual(raw, TEMPLATE.read_bytes())

    def test_cli_refuses_a_reused_workspace(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            redirect_stdout(StringIO()) as log,
            redirect_stderr(StringIO()),
        ):
            self.assertEqual(main(["list"]), 0)
            self.assertIn("P-20", log.getvalue())
            target = str(Path(tmp).resolve() / "one")
            self.assertEqual(main(["prepare", "P-01", target]), 0)
            self.assertEqual(main(["prepare", "P-03", target]), 2)
            self.assertFalse((Path(target) / "tests/auth").exists())
