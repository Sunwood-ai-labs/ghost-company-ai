import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import bench_fixes, pilot_fixes


class BenchFixTests(unittest.TestCase):
    def prepare(self, case):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for name, text in pilot_fixes.files(case).items():
            path = root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(text.encode())
        return root

    def execute(self, case, root):
        source = bench_fixes.program(case)
        self.assertLessEqual(len(source), 8000)
        self.assertEqual(source, bench_fixes.program(case))
        return subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-B", "-u", "-"],
            input=source,
            check=False,
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )

    def test_all_scripts_and_tampering(self):
        for number in range(9, 15):
            case = f"P-{number:02d}"
            with self.subTest(case=case):
                root = self.prepare(case)
                result = self.execute(case, root)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertLess(len(result.stdout), 500)
                self.assertIsNone(bench_fixes.validate(case, root, result.stdout))
                with self.assertRaises(ValueError):
                    bench_fixes.validate(case, root, result.stdout + "成功")
                (root / "extra").mkdir()
                with self.assertRaises(ValueError):
                    bench_fixes.validate(case, root, result.stdout)
                (root / "extra").rmdir()
                for path in root.rglob("*"):
                    if path.is_file():
                        original = path.read_bytes()
                        path.write_bytes(original + b" ")
                        with self.assertRaises(ValueError):
                            bench_fixes.validate(case, root, result.stdout)
                        path.write_bytes(original)

    def test_bad_measurements(self):
        for case, name, contents in (
            ("P-09", "app.py", 'print("wrong")'),
            ("P-10", "test_dates.py", ""),
            ("P-14", "before/labels.py", "def label(code): return str(code)"),
            (
                "P-14",
                "before/labels.py",
                'def label(code): return "other" if code == 0 else "unknown"',
            ),
            ("P-14", "after/labels.py", 'def label(code): return "unknown"'),
        ):
            with self.subTest(case=case, name=name, contents=contents):
                root = self.prepare(case)
                (root / name).write_bytes(contents.encode())
                result = self.execute(case, root)
                if case == "P-09":
                    self.assertIn("wrong", result.stdout)
                    with self.assertRaises(ValueError):
                        bench_fixes.validate(case, root, result.stdout)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, "")

    def test_unknown_case(self):
        with self.assertRaises(ValueError):
            bench_fixes.program("P-15")
        with self.assertRaises(ValueError):
            bench_fixes.validate("P-15", Path("."), "")
