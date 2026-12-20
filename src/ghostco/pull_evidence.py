"""Read-only evidence for a public GitHub pull request and its Actions checks."""

import json
import re
import subprocess
from pathlib import Path

import httpx

from .delivery import _git, _ordinary_index

_PR = re.compile(
    r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100})"
    r"/pull/([1-9][0-9]{0,17})"
)
_LIMIT = 100


def _require(ok, message="GitHub の検査結果が不完全、重複、または不一致です。"):
    if not ok:
        raise ValueError(message)


def _local(root: Path, repo: str) -> tuple[str, str]:
    try:
        root = root.resolve(strict=True)
        top = _git(root, "rev-parse", "--show-toplevel").decode().rstrip("\r\n")
        _require(Path(top).resolve() == root, "作業ツリーのルートを指定してください。")
        origin = _git(root, "config", "--get-all", "remote.origin.url").decode().splitlines()
        _require(origin == [f"https://github.com/{repo}.git"], "origin が一致しません。")
        keys = _git(root, "config", "--name-only", "--list").decode().splitlines()
        _require(
            not any(re.fullmatch(r"filter\..+\.(clean|process)", key) for key in keys),
            "外部フィルターのある作業先は確認できません。",
        )
        branch = _git(root, "symbolic-ref", "--short", "HEAD").decode().rstrip("\r\n")
        sha = _git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
        _require(branch and re.fullmatch("[0-9a-f]{40}", sha))
        _require(
            _ordinary_index(root),
            "検査対象外のファイルがあります。インデックス設定を確認してください。",
        )
        _require(
            not _git(root, "status", "--porcelain=v1", "-uall", "--ignore-submodules=none"),
            "作業ツリーに未確定の変更があります。",
        )
        return branch, sha
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise ValueError("Git の作業先、ブランチ、HEAD を確認できません。") from exc


def _unique_object(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs))
    return result


def _get(client, path):
    # Do not replay Set-Cookie headers between anonymous requests.
    client.cookies.clear()
    with client.stream("GET", path) as response:
        _require(
            response.status_code == 200 and "next" not in response.links,
            "GitHub の公開 API から全件を取得できません。",
        )
        data = bytearray()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            _require(len(data) <= 4_000_000, "GitHub の応答が大きすぎます。")

        result = json.loads(data, object_pairs_hook=_unique_object)
        _require(isinstance(result, dict))
        return result


def _rows(data, key):
    rows = data[key]
    _require(isinstance(rows, list) and len(rows) <= _LIMIT)
    _require(type(data["total_count"]) is int and data["total_count"] == len(rows))
    _require(all(isinstance(row, dict) for row in rows))
    return rows


def _id(value):
    _require(type(value) is int and value > 0)
    return value


def _public(metadata, repo):
    _require(metadata["full_name"] == repo and metadata["private"] is False)
    return _id(metadata["id"])


def _inspect(client, repo, number, branch, sha):
    web = f"https://github.com/{repo}"
    pr = _get(client, f"pulls/{number}")
    _require(pr.get("state") == "open", "公開中の PR をマージ前に指定してください。")
    head, base = pr["head"], pr["base"]
    _require(
        _id(pr["number"]) == number
        and pr["html_url"] == f"{web}/pull/{number}"
        and _public(head["repo"], repo) == _public(base["repo"], repo)
        and head["ref"] == branch
        and head["sha"] == sha,
        "PR のリポジトリ、ブランチ、HEAD が一致しません。",
    )
    runs = _rows(_get(client, f"actions/runs?head_sha={sha}&per_page=100"), "workflow_runs")
    suites = {}
    run_urls = set()
    workflows = set()
    for run in runs:
        suite = _id(run["check_suite_id"])
        event = run["event"]
        key = (_id(run["workflow_id"]), event)
        url = f"{web}/actions/runs/{_id(run['id'])}"
        _require(
            isinstance(event, str)
            and event.strip()
            and suite not in suites
            and key not in workflows
            and url not in run_urls
            and run["html_url"] == url
            and run["head_sha"] == sha
            and run["head_branch"] == branch
            and _public(run["repository"], repo) == head["repo"]["id"]
            and _public(run["head_repository"], repo) == head["repo"]["id"]
            and run["status"] == "completed"
            and run["conclusion"] == "success",
            "Actions の実行が未完了、失敗、重複、または対象外です。",
        )
        workflows.add(key)
        run_urls.add(url)
        if event == "pull_request":
            pulls = run["pull_requests"]
            _require(
                isinstance(pulls, list) and len(pulls) == 1 and _id(pulls[0]["number"]) == number,
                "検査結果と対象の PR の対応を確認できません。",
            )
            linked = pulls[0]
            if "head" in linked:
                _require(linked["head"]["sha"] == sha and linked["head"]["ref"] == branch)
            if "url" in linked:
                _require(linked["url"] == f"https://api.github.com/repos/{repo}/pulls/{number}")
        suites[suite] = (event, url)

    checks = _rows(_get(client, f"commits/{sha}/check-runs?filter=all&per_page=100"), "check_runs")
    seen, ids, passed, skipped = set(), set(), set(), set()
    links = []
    job_urls = set()
    for check in checks:
        suite = _id(check["check_suite"]["id"])
        event, url = suites[suite]
        name, job = check["name"], _id(check["id"])
        _require(isinstance(name, str) and name.strip())
        _require(
            (suite, name) not in seen
            and job not in ids
            and check["html_url"] not in job_urls
            and check["head_sha"] == sha
            and check["app"]["slug"] == "github-actions"
            and check["status"] == "completed"
            and re.fullmatch(re.escape(url) + r"/job/[1-9][0-9]*", check["html_url"])
        )
        seen.add((suite, name))
        ids.add(job)
        job_urls.add(check["html_url"])
        if name == "published" and check["conclusion"] == "skipped":
            skipped.add(suite)
            continue
        _require(check["conclusion"] == "success", "成功していない検査があります。")
        passed.add(suite)
        if event == "pull_request":
            links.append(check["html_url"])
    _require(
        links and passed == set(suites) and all((s, "checks") in seen for s in skipped),
        "対象 PR の検査成功を確認できません。",
    )

    status = _get(client, f"commits/{sha}/status?per_page=100")
    contexts = _rows(status, "statuses")
    _require(status["sha"] == sha and status["state"] == ("success" if contexts else "pending"))
    names = set()
    for row in contexts:
        name = row["context"]
        _require(
            isinstance(name, str)
            and name.strip()
            and name not in names
            and row["state"] == "success"
        )
        names.add(name)
    return links


def verify(workspace: Path, pr_url: str, *, transport=None) -> str:
    """Return verified PR and job links, or raise ValueError without writing anything."""
    match = _PR.fullmatch(pr_url)
    if not match or match[1].split("/")[1] in (".", ".."):
        raise ValueError("公開 GitHub PR の HTTPS URL を指定してください。")
    repo, number = match[1], int(match[2])
    branch, sha = _local(workspace, repo)
    try:
        with httpx.Client(
            base_url=f"https://api.github.com/repos/{repo}/",
            transport=transport,
            timeout=8,
            trust_env=False,
            follow_redirects=False,
            headers={"Accept": "application/vnd.github+json", "Accept-Encoding": "identity"},
        ) as client:
            links = _inspect(client, repo, number, branch, sha)
    except (httpx.HTTPError, KeyError, TypeError, IndexError, RecursionError, UnicodeError) as exc:
        raise ValueError("GitHub の PR と検査結果を確認できません。") from exc
    _require(_local(workspace, repo) == (branch, sha), "確認中に作業先が変わりました。")
    return "\n".join([f"PR {pr_url}", f"HEAD {sha}", *(f"検査成功 {link}" for link in links)])
