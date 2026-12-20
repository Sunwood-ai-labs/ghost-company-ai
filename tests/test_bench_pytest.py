import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.bench_pytest import program, validate
from tools.pilot_pytest import files


def prepare(root, case):
    for name, source in files(case).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")


def execute(root, case):
    return subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-B", "-u", "-"],
        input=program(case),
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        timeout=16,
        check=True,
    ).stdout


class BenchPytestTests(unittest.TestCase):
    def test_case_allowlist(self):
        with self.assertRaises(ValueError):
            program("P-09")

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "requires pytest")
    def test_fixed_proposals(self):
        for number in range(1, 9):
            case = f"P-{number:02}"
            with self.subTest(case=case), TemporaryDirectory() as directory:
                root = Path(directory)
                prepare(root, case)
                self.assertLessEqual(len(program(case)), 8000)
                self.assertNotIn("import tools", program(case))
                output = execute(root, case)
                self.assertLess(len(output), 500)
                validate(case, root, output)
                with self.assertRaises(AssertionError):
                    validate(case, root, output.replace("件", "0件", 1))
                if case == "P-08":
                    result = root / "result.txt"
                    self.assertEqual(result.read_bytes(), output.encode())
                    result.write_bytes(b"")
                else:
                    (root / next(iter(files(case)))).write_bytes(b"changed")
                with self.assertRaises(AssertionError):
                    validate(case, root, output)

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "requires pytest")
    def test_report_follows_real_assertion(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            prepare(root, "P-02")
            path = root / "tests/test_store.py"
            path.write_text(files("P-02")["tests/test_store.py"].replace("33", "32"))
            output = execute(root, "P-02")
            self.assertIn("期待値100・実測値96", output)
            with self.assertRaises(AssertionError):
                validate("P-02", root, output)

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "requires pytest")
    def test_auth_scope_excludes_other_modules(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            prepare(root, "P-03")
            (root / "tests/test_sum.py").write_text("raise RuntimeError('out of scope')")
            self.assertIn("tests/auth のみ 2件中、成功2件", execute(root, "P-03"))
