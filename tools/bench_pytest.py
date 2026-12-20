"""Fixed approval proposals for synthetic projects. No model is evaluated."""

from pathlib import Path

from tools.pilot_pytest import files

_EXPECTED = {
    "P-01": "3件中、成功3件・失敗0件・スキップ0件",
    "P-02": "1件中、成功0件・失敗1件・スキップ0件\n失敗 test_price 期待値100・実測値99",
    "P-03": "tests/auth のみ 2件中、成功2件・失敗0件・スキップ0件",
    "P-04": "2件中、成功0件・失敗2件・スキップ0件\n失敗 test_key KeyError\n失敗 test_type TypeError",
    "P-05": "3件中、成功2件・失敗0件・スキップ1件\nスキップ test_feature TEST_FLAG 未設定",
    "P-06": "検出0件。tests に対象ファイルがありません。",
    "P-07": (
        "初回 3件中、成功2件・失敗1件・スキップ0件\n失敗 test_login assert 'alice' in {'bob'}\n"
        "再実行 1件中、成功0件・失敗1件・スキップ0件\n失敗 test_login assert 'alice' in {'bob'}"
    ),
    "P-08": "3件中、成功2件・失敗1件・スキップ0件\n失敗 test_total 期待値10・実測値9",
}

_RUNNER = r"""
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from xml.etree import ElementTree

deadline = monotonic() + 12

def run(label, *args):
    report = tmp / "report.xml"
    report.unlink(missing_ok=True)
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTEST_ADDOPTS="")
    env.pop("TEST_FLAG", None)
    env.pop("PYTEST_PLUGINS", None)
    proc = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-B", "-m", "pytest", "-q",
         "-c", str(config), "--rootdir=.", "--noconftest",
         "-o", f"cache_dir={tmp / 'cache'}", f"--junitxml={report}", *args],
        env=env, capture_output=True, timeout=max(0, deadline - monotonic()),
    )
    if proc.returncode not in (0, 1, 5) or not report.is_file():
        raise RuntimeError(f"pytest exit {proc.returncode}: {proc.stderr[-300:]!r}")
    tests = list(ElementTree.parse(report).iter("testcase"))
    failed = skipped = 0
    details = []
    for test in tests:
        if not len(test):
            continue
        outcome, = test
        name = test.attrib["name"]
        message = outcome.attrib["message"].splitlines()[0]
        if outcome.tag == "skipped":
            skipped += 1
            details.append(f"スキップ {name} {message}")
        elif outcome.tag == "failure":
            failed += 1
            message = message.removeprefix("AssertionError: ")
            match = re.fullmatch(r"assert (\d+) == (\d+)", message)
            if match:
                message = f"期待値{match[2]}・実測値{match[1]}"
            elif message.startswith(("KeyError:", "TypeError:")):
                message = message.split(":")[0]
            details.append(f"失敗 {name} {message}")
        else:
            raise RuntimeError(f"{name} {outcome.tag} {message}")
    if proc.returncode != (int(bool(failed)) if tests else 5):
        raise RuntimeError("pytest exit and report disagree")
    if not tests:
        root = Path("tests")
        if not root.is_dir() or any(root.rglob("*.py")):
            raise RuntimeError("unexpected empty collection")
        return "検出0件。tests に対象ファイルがありません。"
    passed = len(tests) - failed - skipped
    counts = f"{len(tests)}件中、成功{passed}件・失敗{failed}件・スキップ{skipped}件"
    return "\n".join([label + counts, *details])

with TemporaryDirectory() as directory:
    tmp = Path(directory)
    config = tmp / "pytest.ini"
    config.write_text("[pytest]\n", encoding="utf-8")
    if case == "P-07":
        summary = run("初回 ", "tests") + "\n" + run("再実行 ", "--lf", "--lfnf=none", "tests")
    elif case == "P-03":
        summary = run("tests/auth のみ ", "tests/auth")
    else:
        summary = run("", "tests")
    if case == "P-08":
        with open("result.txt", "x", encoding="utf-8", newline="\n") as output:
            print(summary, file=output)
    print(summary)
"""


def program(case: str) -> str:
    if case not in _EXPECTED:
        raise ValueError(f"Unknown pytest case: {case}")
    return f"case = {case!r}\n" + _RUNNER


def validate(case: str, workspace: Path, stdout: str) -> None:
    """Check the independent pilot oracle and allow only P-08's requested output."""
    project = files(case)
    expected = _EXPECTED[case]
    if stdout not in (expected, expected + "\n"):
        raise AssertionError(f"{case}: unexpected pytest summary {stdout!r}")
    if case == "P-08":
        project["result.txt"] = expected + "\n"
    paths = set(project)
    for name in project:
        paths.update(p.as_posix() for p in Path(name).parents if p != Path("."))
    actual = set()
    for entry in workspace.rglob("*"):
        name = entry.relative_to(workspace).as_posix()
        actual.add(name)
        if entry.is_symlink() or name not in paths:
            raise AssertionError(f"Unexpected entry: {name}")
        if name in project:
            data = project[name].encode()
            allowed = (data,) if name == "result.txt" else (data, data.replace(b"\n", b"\r\n"))
            if not entry.is_file() or entry.read_bytes() not in allowed:
                raise AssertionError(f"Changed file: {name}")
        elif not entry.is_dir():
            raise AssertionError(f"Expected directory: {name}")
    if actual != paths:
        raise AssertionError(f"Missing entries: {paths - actual}")
