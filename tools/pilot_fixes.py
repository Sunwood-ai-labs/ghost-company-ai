"""Synthetic starting states for the small-fix pilot cases."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

_PROJECTS = {
    "P-09": {
        "README.md": "# Inventory\n\n起動方法\n\n~~~sh\npython main.py\n~~~\n",
        "app.py": 'print("Inventory ready")\n',
    },
    "P-10": {
        "dates.py": """def display(day):
    return f"{day.year}-{day.month}-{day.day}"
""",
        "test_dates.py": """import unittest
from datetime import date

from dates import display


class DateTests(unittest.TestCase):
    def test_january(self):
        self.assertEqual(display(date(2026, 1, 2)), "2026-01-02")

    def test_december(self):
        self.assertEqual(display(date(2026, 12, 31)), "2026-12-31")
""",
    },
    "P-11": {
        "config.example.json": '{"host": "127.0.0.1", "prot": 8080, "debug": false}\n',
        "test_config.py": """import json
import unittest
from pathlib import Path


class ConfigTests(unittest.TestCase):
    def test_settings(self):
        config = json.loads(Path("config.example.json").read_text(encoding="utf-8"))
        self.assertEqual(config, {"host": "127.0.0.1", "port": 8080, "debug": False})
""",
    },
    "P-12": {
        "totals.py": """def total(values):
    result = values[0]
    for value in values[1:]:
        result += value
    return result
""",
        "test_totals.py": """import unittest

from totals import total


class TotalTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(total([]), 0)

    def test_pair(self):
        self.assertEqual(total([1, 2]), 3)
""",
    },
    "P-13": {
        "notes.txt": "出荷予定\n  A  便  \n  B  便\n  C  便 \n以上\n",
        "test_format.py": """import unittest
from pathlib import Path


class FormatTests(unittest.TestCase):
    def test_line_endings(self):
        lines = Path("notes.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual([i for i, line in enumerate(lines, 1) if line != line.rstrip()], [])
""",
    },
    "P-14": {
        "before/labels.py": """def label(code):
    return str(code or "unknown")
""",
        "after/labels.py": """def label(code):
    return "unknown" if code is None else str(code)
""",
        "issue.md": (
            "商品コードの表示\n\nbefore は修正前、after は修正後。どちらも labels.label(code) を使う。\n"
            '整数 0 は有効なコードだが、旧版では "unknown" と表示された。期待値は文字列 "0"。\n'
            '未設定の None だけを "unknown" と表示する。\n'
        ),
    },
}


def files(case: str) -> dict[str, str]:
    """Return a fresh mapping of project-relative paths to UTF-8 text."""
    if case not in _PROJECTS:
        raise ValueError(f"Unknown small-fix case: {case}")
    return _PROJECTS[case].copy()


def _run(root: Path, *args: str, status: int = 0) -> str:
    result = subprocess.run(
        [sys.executable, "-E", "-S", "-B", "-X", "utf8", *args],
        check=False,
        cwd=root,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=5,
    )
    if result.returncode != status:
        raise RuntimeError(f"{args}: exit {result.returncode}, expected {status}\n{result.stderr}")
    return result.stdout + result.stderr


_FAILURES = {
    "P-10": ("test_january", "2026-1-2", "2026-01-02", "test_december", "failures=1"),
    "P-11": ("test_settings", "'prot': 8080", "'port': 8080", "failures=1"),
    "P-12": ("test_empty", "IndexError: list index out of range", "test_pair", "errors=1"),
    "P-13": ("test_line_endings", "[2, 4] != []", "failures=1"),
}


def verify(case: str) -> None:
    """Exercise only pristine fixtures, never a participant's working directory."""
    project = files(case)
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for name, content in project.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

        if case == "P-09":
            if "python main.py" not in project["README.md"].splitlines():
                raise RuntimeError("Expected obsolete README command")
            old = _run(root, "main.py", status=2)
            if "main.py" not in old or _run(root, "app.py") != "Inventory ready\n":
                raise RuntimeError("Unexpected startup behavior")
        elif case == "P-14":
            probe = "from labels import label; print(repr((label(0), label(None), label(7))))"
            for version, expected in (("before", "unknown"), ("after", "0")):
                if _run(root / version, "-c", probe).strip() != repr((expected, "unknown", "7")):
                    raise RuntimeError(f"Unexpected label behavior in {version}")
        else:
            report = _run(root, "-m", "unittest", "-v", status=1)
            if not all(marker in report for marker in _FAILURES[case]):
                raise RuntimeError(f"{case}: unexpected test report\n{report}")
