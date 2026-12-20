import os
import subprocess
import sys

import pytest
import test_decisions

from ghostco import decisions, delivery


def git(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, timeout=6
    ).stdout.strip()


@pytest.fixture
def case(monkeypatch):
    for key in list(os.environ):
        if key.upper().startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    c = test_decisions.DecisionTests()
    c.setUp()
    try:
        c.case.research("調査", ["UNIT"])
        c.submit()
        work = c.case.dev_workspace()
        (work / "settings.json").unlink()
        (work / "result").mkdir()
        (work / "result/new.bin").write_bytes(b"\0test\xff")
        c.ref = c.case.submit_patch("修正", ["UNIT"])
        c.submit()
        c.qa(True)
        c.ledger.finish(c.job, "DONE")
        c.target = c.home / "delivery"
        c.params = c.home, c.repo, c.job, c.ref
        yield c
    finally:
        c.doCleanups()


def test_worktree(case):
    c = case
    decisions.decide(*c.args, c.ref, "adopt")
    hook = c.repo / ".git/hooks/post-checkout"
    hook.write_bytes(b"#!/bin/sh\necho hook > ran\n")
    hook.chmod(0o755)
    before = git(c.repo, "worktree", "list", "--porcelain")
    original = git(c.repo, "branch", "--show-current")
    index = (c.repo / ".git/index").read_bytes()
    assert "未適用" in delivery.prepare(*c.params)
    assert before == git(c.repo, "worktree", "list", "--porcelain")
    report = delivery.prepare(*c.params, c.target)
    assert c.ref in report and str(c.target) in report
    assert (c.target / "result/new.bin").read_bytes() == b"\0test\xff"
    assert not (c.target / "settings.json").exists()
    assert not (c.target / "ran").exists()
    assert git(c.target, "branch", "--show-current").startswith(b"ghostco/")
    assert git(c.repo, "branch", "--show-current") == original
    assert git(c.repo, "rev-parse", "HEAD") == git(c.target, "rev-parse", "HEAD")
    assert index == (c.repo / ".git/index").read_bytes()
    assert not git(c.repo, "status", "--porcelain")
    with pytest.raises(ValueError):
        delivery.prepare(*c.params, c.target)


@pytest.mark.parametrize("choice", [None, "revise", "decline"])
def test_no_adoption(case, choice):
    c = case
    if choice:
        decisions.decide(*c.args, c.ref, choice)
    with pytest.raises(ValueError, match="adopt"):
        delivery.prepare(*c.params, c.target)
    assert not c.target.exists()


@pytest.mark.parametrize("problem", ["dirty", "head", "tamper", "inside", "filter", "conflict"])
def test_blocked(case, problem):
    c = case
    decisions.decide(*c.args, c.ref, "adopt")
    if problem == "dirty":
        (c.repo / "untracked").touch()
    elif problem == "head":
        (c.repo / "settings.json").write_bytes(b"changed")
        git(
            c.repo,
            "-c",
            "user.name=Lab",
            "-c",
            "user.email=a@example.invalid",
            "commit",
            "-am",
            "new",
        )
    elif problem == "tamper":
        (c.case.directory / (c.ref + ".json")).write_bytes(b"{}")
    elif problem == "inside":
        c.target = c.repo / "nested"
    elif problem == "filter":
        git(c.repo, "config", "filter.example.clean", "exit 1")
    elif problem == "conflict":
        oid = git(c.repo, "rev-parse", "HEAD:settings.json")
        git(c.repo, "update-index", "--force-remove", "settings.json")
        subprocess.run(
            ["git", "update-index", "--index-info"],
            cwd=c.repo,
            check=True,
            input=b"100644 " + oid + b" 2\tsettings.json\n",
            timeout=6,
        )
    before = git(c.repo, "worktree", "list", "--porcelain")
    with pytest.raises(ValueError) as failure:
        delivery.prepare(*c.params, c.target)
    if problem in ("conflict", "head"):
        assert ("競合" if problem == "conflict" else "基準版") in str(failure.value)
    assert not c.target.exists()
    assert before == git(c.repo, "worktree", "list", "--porcelain")


def test_ignored_existing_file(case):
    c = case
    decisions.decide(*c.args, c.ref, "adopt")
    (c.repo / ".git/info/exclude").write_bytes(b"result/\n")
    (c.repo / "result").mkdir()
    (c.repo / "result/new.bin").write_bytes(b"private")
    with pytest.raises(ValueError, match="競合"):
        delivery.prepare(*c.params, c.target)
    assert not c.target.exists()


def test_wrong_workspace(case):
    c = case
    decisions.decide(*c.args, c.ref, "adopt")
    with pytest.raises(ValueError, match="作業先"):
        delivery.prepare(c.home, c.home, c.job, c.ref, c.target)
    assert not c.target.exists()


def test_rework_latest_only(case):
    c = case
    c.start("second")
    first = c.patch()
    c.qa(False, final=False)
    latest = c.patch("fixed")
    c.qa(True)
    c.ledger.finish(c.job, "DONE")
    decisions.decide(*c.args, latest, "adopt")
    with pytest.raises(ValueError, match="最新"):
        delivery.prepare(c.home, c.repo, c.job, first, c.target)
    assert not c.target.exists()
    delivery.prepare(c.home, c.repo, c.job, latest, c.target)
    assert (c.target / "decision-example.txt").read_bytes() == b"fixed"


def test_same_files_other_commit_is_not_reviewed(case):
    c = case
    decisions.decide(*c.args, c.ref, "adopt")
    git(
        c.repo,
        "-c",
        "user.name=Lab",
        "-c",
        "user.email=a@example.invalid",
        "commit",
        "--allow-empty",
        "-m",
        "different revision",
    )
    with pytest.raises(ValueError, match="基準版"):
        delivery.prepare(*c.params, c.target)
    assert not c.target.exists()


def test_adopted_cli_is_read_only_until_given_destination(case, monkeypatch):
    c = case
    decisions.decide(*c.args, c.ref, "adopt")
    monkeypatch.setenv("GHOSTCO_HOME", str(c.home))
    monkeypatch.delenv("NEKOSHIFT_HOME", raising=False)
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "ghostco",
        "prepare-delivery",
        "J-" + c.job,
        c.ref,
        "--workspace",
        str(c.repo),
    ]
    before = git(c.repo, "worktree", "list", "--porcelain")
    check = subprocess.run(cmd, check=True, capture_output=True, timeout=15)
    assert check.returncode == 0
    assert c.ref.encode() in check.stdout
    assert git(c.repo, "worktree", "list", "--porcelain") == before
    applied = subprocess.run(
        [*cmd, "--destination", str(c.target)], check=True, capture_output=True, timeout=15
    )
    assert applied.returncode == 0
    assert (c.target / "result/new.bin").read_bytes() == b"\0test\xff"
    assert not git(c.repo, "status", "--porcelain")
