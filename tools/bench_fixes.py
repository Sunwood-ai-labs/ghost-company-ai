"""Deterministic approval fixtures for synthetic projects only. No model assessment."""

from pathlib import Path

from tools import pilot_fixes

_REGRESSION = """import unittest

from labels import label


class LabelTests(unittest.TestCase):
    def test_zero(self):
        self.assertEqual(label(0), "0")

    def test_missing(self):
        self.assertEqual(label(None), "unknown")


if __name__ == "__main__":
    unittest.main(verbosity=2)
"""

_COMMON = r"""import re
import subprocess
import sys
from pathlib import Path


def run(*args, cwd=".", source=None):
    return subprocess.run(
        [sys.executable, "-E", "-S", "-B", "-X", "utf8", *args],
        cwd=cwd, input=source, capture_output=True, encoding="utf-8", timeout=6,
    )


def edit(name, old, new):
    path = Path(name)
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise ValueError(name)
    path.write_bytes(text.replace(old, new).encode())


def tests(result, expected, regression=False):
    report = result.stderr
    names = re.findall(r"^(test_\w+) .* \.\.\. ok$", report, re.M)
    if (result.returncode != int(regression) or sorted(names) != sorted(expected)
            or f"Ran {len(expected) + int(regression)} test" not in report
            or not report.rstrip().endswith("FAILED (failures=1)" if regression else "OK")):
        raise RuntimeError(report[:300])
    if regression and ("FAIL: test_zero " not in report
                       or "AssertionError: 'unknown' != '0'" not in report):
        raise RuntimeError(report[:300])
    return len(names)

"""

_ACTIONS = {
    "P-09": """edit("README.md", "python main.py", "python app.py")
command = Path("README.md").read_text(encoding="utf-8").splitlines()[5]
if command != "python app.py":
    raise ValueError(command)
result = run(command.split()[1])
result.check_returncode()
print(f"README.md の起動例を {command} に変更。起動結果は {result.stdout.strip()}。")
""",
    "P-10": """edit("dates.py", "{day.month}-{day.day}", "{day.month:02d}-{day.day:02d}")
count = tests(run("-m", "unittest", "-v"), ["test_january", "test_december"])
print(f"月と日を2桁に変更。2026-01-02 を含む日付テスト{count}件に合格。")
""",
    "P-11": """edit("config.example.json", '"prot"', '"port"')
count = tests(run("-m", "unittest", "-v"), ["test_settings"])
print(f"設定例の prot を port に修正。設定テスト{count}件に合格。")
""",
    "P-12": r"""edit("totals.py", "    result = values[0]", "    if not values:\n        return 0\n    result = values[0]")
count = tests(run("-m", "unittest", "-v"), ["test_empty", "test_pair"])
print(f"空の一覧では0を返すように変更。[1, 2] の合計を含むテスト{count}件に合格。")
""",
    "P-13": r"""path = Path("notes.txt")
lines = path.read_text(encoding="utf-8").splitlines()
clean = [line.rstrip(" ") for line in lines]
changed = [str(i) for i, (a, b) in enumerate(zip(lines, clean), 1) if a != b]
path.write_bytes(("\n".join(clean) + "\n").encode())
count = tests(run("-m", "unittest", "-v"), ["test_line_endings"])
print(f"{'、'.join(changed)}行目の行末空白を削除。整形テスト{count}件に合格。")
""",
    "P-14": f"source = {_REGRESSION!r}\n"
    + """with Path("test_labels.py").open("xb") as stream:
    stream.write(source.encode())
test = Path("test_labels.py").read_text(encoding="utf-8")
old = tests(run("-", cwd="before", source=test), ["test_missing"], regression=True)
new = tests(run("-", cwd="after", source=test), ["test_zero", "test_missing"])
print(f"商品コード0と未設定の回帰テストを追加。旧版は0で失敗（{old}件合格）、修正版は{new}件合格。")
""",
}


def program(case: str) -> str:
    """Return the stdin script for the Host's approved Python action."""
    if case not in _ACTIONS:
        raise ValueError(case)
    return _COMMON + _ACTIONS[case]


# Independent expected bytes and reports. Never execute data from a returned workspace.
_EXPECTED = {
    "P-09": (
        "README.md",
        "# Inventory\n\n起動方法\n\n~~~sh\npython app.py\n~~~\n",
        "README.md の起動例を python app.py に変更。起動結果は Inventory ready。",
    ),
    "P-10": (
        "dates.py",
        'def display(day):\n    return f"{day.year}-{day.month:02d}-{day.day:02d}"\n',
        "月と日を2桁に変更。2026-01-02 を含む日付テスト2件に合格。",
    ),
    "P-11": (
        "config.example.json",
        '{"host": "127.0.0.1", "port": 8080, "debug": false}\n',
        "設定例の prot を port に修正。設定テスト1件に合格。",
    ),
    "P-12": (
        "totals.py",
        """def total(values):
    if not values:
        return 0
    result = values[0]
    for value in values[1:]:
        result += value
    return result
""",
        "空の一覧では0を返すように変更。[1, 2] の合計を含むテスト2件に合格。",
    ),
    "P-13": (
        "notes.txt",
        "出荷予定\n  A  便\n  B  便\n  C  便\n以上\n",
        "2、4行目の行末空白を削除。整形テスト1件に合格。",
    ),
    "P-14": (
        "test_labels.py",
        _REGRESSION,
        "商品コード0と未設定の回帰テストを追加。旧版は0で失敗（1件合格）、修正版は2件合格。",
    ),
}


def validate(case: str, workspace: Path, stdout: str) -> None:
    expected = pilot_fixes.files(case)
    target, content, report = _EXPECTED[case]
    expected[target] = content
    if stdout not in (report, report + "\n"):
        raise ValueError(f"{case}: unexpected report")
    directories = {Path(name).parent for name in expected} | {Path(".")}
    entries = {Path(name) for name in expected} | (directories - {Path(".")})
    for directory in sorted(directories, key=lambda p: len(p.parts)):
        path = workspace / directory
        if path.is_symlink() or not path.is_dir():
            raise ValueError(f"{case}: unexpected directory {directory}")
        names = {entry.name for entry in entries if entry.parent == directory}
        if {child.name for child in path.iterdir()} != names:
            raise ValueError(f"{case}: unexpected entries in {directory}")
    for name, text in expected.items():
        path = workspace / name
        if path.is_symlink() or not path.is_file() or path.read_bytes() != text.encode():
            raise ValueError(f"{case}: unexpected file {name}")
