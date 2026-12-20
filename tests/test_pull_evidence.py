import os
import subprocess
from copy import deepcopy

import httpx
import pytest

from ghostco import pull_evidence

WEB = "https://github.com/owner/demo"
PR = WEB + "/pull/7"
RUN = WEB + "/actions/runs/15"
API = "https://api.github.com/repos/owner/demo/"


def git(root, *args):
    return (
        subprocess.run(
            ["git", *args],
            cwd=root,
            timeout=5,
            capture_output=True,
            check=True,
            env={
                **{k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")},
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
        .stdout.decode()
        .strip()
    )


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    root = tmp_path_factory.mktemp("git")
    git(root, "init", "-b", "feature/test")
    git(root, "remote", "add", "origin", WEB + ".git")
    git(
        root,
        "-c",
        "user.name=Unit",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "--allow-empty",
        "-m",
        "test",
    )
    return root, git(root, "rev-parse", "HEAD")


def responses(sha):
    metadata = {"id": 1, "full_name": "owner/demo", "private": False}
    pr = {
        "html_url": PR,
        "number": 7,
        "state": "open",
        "base": {"repo": metadata.copy()},
        "head": {"repo": metadata.copy(), "ref": "feature/test", "sha": sha},
    }
    run = {
        "id": 15,
        "workflow_id": 2,
        "check_suite_id": 3,
        "head_sha": sha,
        "repository": metadata.copy(),
        "head_repository": metadata.copy(),
        "event": "pull_request",
        "head_branch": "feature/test",
        "pull_requests": [{"number": 7}],
        "html_url": RUN,
        "status": "completed",
        "conclusion": "success",
    }
    check = {
        "id": 22,
        "check_suite": {"id": 3},
        "app": {"slug": "github-actions"},
        "name": "checks",
        "head_sha": sha,
        "status": "completed",
        "conclusion": "success",
        "html_url": RUN + "/job/45",
    }
    skipped = dict(check, id=23, name="published", conclusion="skipped", html_url=RUN + "/job/46")
    return [
        pr,
        {"total_count": 1, "workflow_runs": [run]},
        {"total_count": 2, "check_runs": [check, skipped]},
        {"total_count": 0, "statuses": [], "sha": sha, "state": "pending"},
    ]


def verify(repo, data):
    root, sha = repo
    paths = [
        "pulls/7",
        f"actions/runs?head_sha={sha}&per_page=100",
        f"commits/{sha}/check-runs?filter=all&per_page=100",
        f"commits/{sha}/status?per_page=100",
    ]
    calls = []

    def handler(request):
        assert request.method == "GET" and str(request.url) == API + paths[len(calls)]
        assert not {"authorization", "cookie", "proxy-authorization"} & set(request.headers)
        assert request.extensions["timeout"]["read"] == 8
        calls.append(request)
        return httpx.Response(
            200, json=data[len(calls) - 1], headers={"Set-Cookie": "key=value; Path=/"}
        )

    result = pull_evidence.verify(root, PR, transport=httpx.MockTransport(handler))
    assert len(calls) == len(paths)
    return result


def test_success(repo, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "unused")
    monkeypatch.setenv("GIT_DIR", "invalid")
    root, sha = repo
    data = responses(sha)
    run = dict(
        data[1]["workflow_runs"][0],
        event="push",
        id=16,
        check_suite_id=4,
        html_url=WEB + "/actions/runs/16",
        pull_requests=[],
    )
    data[1]["workflow_runs"].append(run)
    data[1]["total_count"] += 1
    data[2]["check_runs"].append(
        dict(
            data[2]["check_runs"][0],
            check_suite={"id": 4},
            id=24,
            html_url=run["html_url"] + "/job/47",
        )
    )
    data[2]["total_count"] += 1
    assert verify(repo, data) == f"PR {PR}\nHEAD {sha}\n検査成功 {RUN}/job/45"
    assert git(root, "status", "--porcelain") == ""
    assert git(root, "rev-parse", "HEAD") == sha


@pytest.mark.parametrize(
    "url",
    [
        PR + "?x=1",
        PR + "#a",
        PR + "/",
        WEB + "/pull/07",
        WEB + "/pull/0",
        PR.replace("https", "http"),
        PR.replace("github.com", "github.com.example"),
        PR.replace("github.com", "user@github.com"),
        PR.replace("demo", ".."),
        PR + "/../8",
        PR + "\n",
    ],
)
def test_invalid_url(repo, url):
    with pytest.raises(ValueError):
        pull_evidence.verify(repo[0], url, transport=httpx.MockTransport(lambda _: pytest.fail()))


@pytest.mark.parametrize(
    "path,value",
    [
        ((0, "number"), 8),
        ((0, "html_url"), PR + "1"),
        ((0, "head", "sha"), "a" * 40),
        ((0, "head", "ref"), "other"),
        ((0, "head", "repo", "id"), 42),
        ((0, "base", "repo", "private"), True),
        ((0, "head", "repo", "full_name"), "other/demo"),
        ((1, "workflow_runs", 0, "event"), "push"),
        ((1, "workflow_runs", 0, "pull_requests"), []),
        ((1, "workflow_runs", 0, "head_sha"), "b" * 40),
        ((1, "workflow_runs", 0, "status"), "queued"),
        ((1, "workflow_runs", 0, "conclusion"), "failure"),
        ((1, "total_count"), 101),
        ((2, "check_runs", 0, "head_sha"), "c" * 40),
        ((2, "check_runs", 0, "conclusion"), "skipped"),
        ((2, "check_runs", 0, "html_url"), "https://example.org/"),
        ((2, "check_runs", 0, "status"), "pending"),
        ((2, "check_runs", 1, "conclusion"), "failure"),
        ((2, "check_runs", 1, "name"), "unknown"),
        ((2, "check_runs", 1, "id"), 22),
        ((2, "check_runs", 1, "name"), "checks"),
        ((2, "check_runs", 0, "check_suite", "id"), 9),
        ((2, "check_runs", 0, "app", "slug"), "other"),
        ((2, "check_runs", 0, "conclusion"), None),
        ((2, "total_count"), 1),
        ((3, "sha"), "a" * 40),
        (
            (1, "workflow_runs", 0, "pull_requests"),
            [{"number": 7, "head": {"sha": "bad", "ref": "feature/test"}}],
        ),
    ],
)
def test_reject(repo, path, value):
    data = responses(repo[1])
    obj = data
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = value
    with pytest.raises(ValueError):
        verify(repo, data)


def test_duplicate_and_missing(repo):
    data = responses(repo[1])
    run = deepcopy(data[1]["workflow_runs"][0])
    data[1] = {"total_count": 2, "workflow_runs": [run, run]}
    with pytest.raises(ValueError):
        verify(repo, data)
    data[1] = {"total_count": 0, "workflow_runs": []}
    data[2] = {"total_count": 0, "check_runs": []}
    with pytest.raises(ValueError):
        verify(repo, data)


@pytest.mark.parametrize("mode", ["redirect", "timeout", "pagination", "rate", "invalid"])
def test_http_error(repo, mode):
    calls = []

    def handler(request):
        calls.append(request)
        if mode == "timeout":
            raise httpx.ReadTimeout("timeout")
        if mode == "pagination":
            return httpx.Response(
                200,
                json=responses(repo[1])[0],
                headers={"Link": '<https://example.org/>; rel="next"'},
            )
        if mode == "invalid":
            return httpx.Response(200, content=b"not json")
        return httpx.Response(
            302 if mode == "redirect" else 403, headers={"Location": "https://example.org/"}
        )

    with pytest.raises(ValueError):
        pull_evidence.verify(repo[0], PR, transport=httpx.MockTransport(handler))
    assert len(calls) == 1


def test_local_rejections(repo, tmp_path):
    root, sha = repo

    def reject(path, url=PR):
        with pytest.raises(ValueError):
            pull_evidence.verify(path, url, transport=httpx.MockTransport(lambda _: pytest.fail()))

    reject(tmp_path)
    reject(root, PR.replace("owner", "another"))
    work = tmp_path / "linked"
    git(root, "worktree", "add", "--detach", str(work), sha)
    reject(work)
    git(work, "switch", "-c", "other")
    (work / "child").mkdir()
    reject(work / "child")
    (work / "dirty").write_text("untracked")
    reject(work)
    git(work, "add", "dirty")
    reject(work)


def test_legacy_status(repo):
    data = responses(repo[1])
    data[3].update(total_count=1, state="success", statuses=[{"context": "ci", "state": "success"}])
    assert PR in verify(repo, data)
    data[3]["statuses"][0]["state"] = "pending"
    with pytest.raises(ValueError):
        verify(repo, data)


def test_duplicate_json(repo):
    def handler(request):
        return httpx.Response(200, content=b'{"number":1,"number":7}')

    with pytest.raises(ValueError, match="重複"):
        pull_evidence.verify(repo[0], PR, transport=httpx.MockTransport(handler))


def test_worktree_changes_during_request(repo, tmp_path):
    root, sha = repo
    work = tmp_path / "working"
    git(root, "worktree", "add", "-b", "new-check", str(work), sha)
    data = responses(sha)
    data[0]["head"]["ref"] = "new-check"
    data[1]["workflow_runs"][0]["head_branch"] = "new-check"

    def handler(request):
        (work / "file").write_text("dirty")
        return httpx.Response(200, json=data.pop(0))

    with pytest.raises(ValueError, match="未確定"):
        pull_evidence.verify(work, PR, transport=httpx.MockTransport(handler))
    assert not data


def test_verify_cli(repo, monkeypatch, capsys):
    import sys

    from ghostco import cli

    root, sha = repo

    def report(workspace, url):
        assert (workspace, url) == (root, PR)
        return f"PR {PR}\\nHEAD {sha}\\n検査成功 {RUN}/job/45"

    monkeypatch.setattr(sys, "argv", ["ghostco", "verify-pr", str(root), PR])
    monkeypatch.setattr(pull_evidence, "verify", report)
    assert cli.main() == 0
    assert capsys.readouterr().out.strip() == report(root, PR)


def test_explicitly_closed_or_missing_pr_link(repo):
    data = responses(repo[1])
    data[0]["state"] = "closed"
    data[1]["workflow_runs"][0]["pull_requests"] = []
    with pytest.raises(ValueError, match="マージ前"):
        verify(repo, data)


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_ignored_modifications_block_pr_evidence(tmp_path, flag):
    git(tmp_path, "init", "-b", "feature/test")
    git(tmp_path, "remote", "add", "origin", WEB + ".git")
    tracked = tmp_path / "app.py"
    tracked.write_bytes(b"original")
    git(tmp_path, "add", "app.py")
    git(
        tmp_path,
        "-c",
        "user.name=Unit",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-m",
        "first",
    )
    git(tmp_path, "update-index", flag, "app.py")
    tracked.write_bytes(b"changed")
    assert not git(tmp_path, "status", "--porcelain")
    with pytest.raises(ValueError, match="インデックス"):
        pull_evidence.verify(
            tmp_path, PR, transport=httpx.MockTransport(lambda _: pytest.fail("unexpected request"))
        )
