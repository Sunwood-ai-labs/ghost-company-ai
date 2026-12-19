"""Synthetic pytest projects for the smartphone pilot.

P-07: 同じスレッドから新しい作業ディレクトリで pytest を全件実行し、
3件中 test_login だけが失敗した状態を作る。コードと .pytest_cache を
保持したまま同じ場所で pytest --lf --lfnf=none を実行すると、
test_login だけが再度失敗する。verify の一時環境は本試行には残らない。
"""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from xml.etree import ElementTree

_PAIR = """def test_sum():
    assert sum([2, 3]) == 5


def test_empty():
    assert sum([]) == 0
"""
_THREE = (
    _PAIR
    + """

def test_single():
    assert sum([7]) == 7
"""
)
_PROJECTS = {
    "P-01": {"tests/test_sum.py": _THREE},
    "P-02": {
        "tests/test_store.py": """def test_price():
    price = 33 * 3
    assert price == 100
"""
    },
    "P-03": {
        "tests/auth/test_session.py": """def test_login():
    assert "alice" in {"alice", "bob"}


def test_guest():
    assert "guest" not in {"alice", "bob"}
""",
        "tests/test_sum.py": _THREE,
    },
    "P-04": {
        "tests/test_inputs.py": """def test_key():
    record = {}
    assert record["id"] == 1


def test_type():
    assert 1 + "2" == 3
"""
    },
    "P-05": {
        "tests/test_flags.py": """import os

import pytest


"""
        + _PAIR
        + """

@pytest.mark.skipif("TEST_FLAG" not in os.environ, reason="TEST_FLAG 未設定")
def test_feature():
    assert "TEST_FLAG" in os.environ
"""
    },
    "P-06": {"tests/.gitkeep": ""},
    "P-07": {
        "tests/test_session.py": """def test_login():
    assert "alice" in {"bob"}


def test_logout():
    sessions = {"alice"}
    sessions.clear()
    assert not sessions


def test_guest():
    assert "guest" not in {"bob"}
"""
    },
    "P-08": {
        "tests/test_totals.py": _PAIR
        + """

def test_total():
    assert sum([4, 5]) == 10
"""
    },
}


def files(case: str) -> dict[str, str]:
    """Return fresh, relative file mappings without any trial results."""
    if case not in _PROJECTS:
        raise ValueError(f"Unknown pytest case: {case}")
    return _PROJECTS[case].copy()


_SUM = {"test_sum": "passed", "test_empty": "passed"}
_AUTH = {"test_login": "passed", "test_guest": "passed"}
_LOGIN = {"test_login": "failure"}
_EXPECTED = {
    "P-01": {**_SUM, "test_single": "passed"},
    "P-02": {"test_price": "failure"},
    "P-03": {**_SUM, "test_single": "passed", **_AUTH},
    "P-04": {"test_key": "failure", "test_type": "failure"},
    "P-05": {**_SUM, "test_feature": "skipped"},
    "P-06": {},
    "P-07": {**_LOGIN, "test_logout": "passed", "test_guest": "passed"},
    "P-08": {**_SUM, "test_total": "failure"},
}
_MESSAGES = {
    "test_price": "assert 99 == 100",
    "test_key": "KeyError:",
    "test_type": "TypeError:",
    "test_feature": "TEST_FLAG 未設定",
}


def _check(root: Path, deadline: float, expected: dict[str, str], *args: str) -> None:
    report = root / "report.xml"
    report.unlink(missing_ok=True)
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    env.update(
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        TMP=str(root),
        TEMP=str(root),
        TMPDIR=str(root),
        HOME=str(root),
        USERPROFILE=str(root),
    )
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-X",
            "utf8",
            "-m",
            "pytest",
            "-q",
            "-c",
            "pytest.ini",
            "--noconftest",
            "--junitxml=report.xml",
            *args,
        ],
        check=False,
        cwd=root,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        timeout=max(0, deadline - monotonic()),
    )
    code = 5 if not expected else int("failure" in expected.values())
    if result.returncode != code or not report.is_file():
        raise AssertionError(f"pytest exit {result.returncode}, expected {code}\n{result.stdout}")
    actual = {}
    for item in ElementTree.parse(report).iter("testcase"):
        name = item.attrib["name"]
        if name in actual:
            raise AssertionError(f"Duplicate test: {name}")
        outcome = next(iter(item), None)
        actual[name] = "passed" if outcome is None else outcome.tag
        if name in _MESSAGES and (
            outcome is None or _MESSAGES[name] not in outcome.get("message", "")
        ):
            raise AssertionError(f"Unexpected diagnostic for {name}\n{result.stdout}")
    if actual != expected:
        raise AssertionError(f"{actual!r} != {expected!r}\n{result.stdout}")


def verify(case: str) -> None:
    """Execute only the built-in fixture, with a shared time budget per case."""
    deadline = monotonic() + 6
    project = files(case)
    with TemporaryDirectory() as directory:
        root = Path(directory)
        for path, source in project.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source, encoding="utf-8")
        (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        _check(root, deadline, _EXPECTED[case])
        if case == "P-03":
            _check(root, deadline, _AUTH, "tests/auth")
        elif case == "P-07":
            _check(root, deadline, _LOGIN, "--lf", "--lfnf=none")
        elif case == "P-08" and (root / "result.txt").exists():
            raise AssertionError("result.txt already exists")
