"""Read the current issue, PR and status of one registered repository."""

import asyncio
import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass

import httpx

from .forge_config import Repository


class Unavailable(ValueError):
    """A fixed error code, never an upstream response or a request URL."""


@contextmanager
def credentials(repositories):
    saved = {
        name: os.environ.pop(name)
        for name in tuple(os.environ)
        if name.startswith("GHOSTCO_FORGE_")
    }
    try:
        yield {r: saved[r.token_env] for r in repositories if r.token_env in saved}
    finally:
        os.environ.update(saved)


@dataclass(frozen=True)
class Snapshot:
    repo_id: int
    issue: str = ""
    pr: str = ""
    head: str = ""
    checks: str = ""


def _require(ok):
    if not ok:
        raise Unavailable("data")


async def _get(client, path):
    async with client.stream("GET", path) as response:
        if response.status_code in (401, 403, 404, 429):
            raise Unavailable("access")
        _require(
            response.status_code == 200
            and response.headers.get("Content-Encoding", "identity") == "identity"
        )
        _require("next" not in response.links)
        payload = bytearray()
        async for chunk in response.aiter_bytes():
            _require(len(payload) + len(chunk) <= 2_000_000)
            payload.extend(chunk)
        value = json.loads(payload)
        _require(isinstance(value, dict))
        return value


def _target(obj, repo, repo_id):
    _require(
        isinstance(obj, dict)
        and obj.get("full_name") == repo.repo
        and type(obj.get("id")) is int
        and obj["id"] == repo_id
        and repo_id > 0
    )


def _state(obj, number):
    _require(
        type(obj.get("number")) is int
        and obj["number"] == number
        and obj.get("state") in ("open", "closed")
    )
    return obj["state"]


async def _pull(c, repo, repo_id, number):
    data = await _get(c, f"pulls/{number}")
    state = _state(data, number)
    _target(data["base"]["repo"], repo, repo_id)
    head = data["head"]["sha"]
    _require(isinstance(head, str) and re.fullmatch("[0-9a-f]{40}", head))
    _require(type(data.get("merged")) is bool and (not data["merged"] or state == "closed"))
    return ("merged" if data["merged"] else state, head)


def _rows(value, key):
    rows = value[key]
    if rows is None and key == "statuses" and value["total_count"] == 0:
        rows = []
    _require(
        isinstance(rows, list)
        and type(value["total_count"]) is int
        and value["total_count"] == len(rows) <= 100
    )
    _require(all(isinstance(item, dict) for item in rows))
    return rows


async def _statuses(c, repo, repo_id, head):
    github = repo.provider == "github"
    data = await _get(c, f"commits/{head}/status?" + ("per_page=100" if github else "limit=100"))
    _target(data["repository"], repo, repo_id)
    _require(data.get("sha") == head)
    rows = _rows(data, "statuses")
    outcomes = set()
    if rows:
        _require(
            len({r["context"] for r in rows}) == len(rows)
            and all(isinstance(r["context"], str) and r["context"] for r in rows)
        )
        outcomes.add(data["state"])
        for r in rows:
            outcomes.add(r["state" if github else "status"])
    if github:
        data = await _get(c, f"commits/{head}/check-runs?per_page=100&filter=latest")
        runs = _rows(data, "check_runs")
        _require(len({r["id"] for r in runs}) == len(runs))
        for run in runs:
            _require(run["head_sha"] == head)
            if run["status"] == "completed":
                if run["conclusion"] not in ("skipped", "neutral"):
                    outcomes.add(run["conclusion"])
            else:
                _require(
                    run["status"] in ("queued", "pending", "requested", "in_progress", "waiting")
                    and run["conclusion"] is None
                )
                outcomes.add("pending")
    if outcomes.intersection(
        {
            "failure",
            "error",
            "cancelled",
            "timed_out",
            "action_required",
            "startup_failure",
            "stale",
        }
    ):
        return "failure"
    if outcomes.difference({"success", "pending", "running"}):
        return "unknown"
    if outcomes.intersection({"pending", "running"}):
        return "pending"
    return "success" if outcomes else "none"


_ERRORS = (KeyError, TypeError, ValueError, RecursionError, httpx.HTTPError)


async def fetch(
    repo: Repository, issue: int | None, pr: int | None, token: str = "", *, transport=None
) -> Snapshot:
    """Fetch by validated numbers only. Never follow an upstream URL or retry."""
    _require(
        isinstance(repo, Repository)
        and issue != pr
        and all(n is None or type(n) is int and 1 <= n <= 2147483647 for n in (issue, pr))
    )
    return await _inspect(repo, issue, pr, token, transport)


async def check(repo: Repository, token: str = "") -> None:
    await _inspect(repo, None, None, token, None)


async def _inspect(repo, issue, pr, token, transport):
    github = repo.provider == "github"
    origin = "https://api.github.com" if github else repo.base_url + "/api/v1"
    headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
    if repo.token_env:
        if not re.fullmatch(r"[!-~]{1,512}", token):
            raise Unavailable("credential")
        headers["Authorization"] = ("Bearer " if github else "token ") + token
    elif token:
        raise Unavailable("credential")
    try:
        async with (
            asyncio.timeout(12),
            httpx.AsyncClient(
                base_url=f"{origin}/repos/{repo.repo}/",
                headers=headers,
                trust_env=False,
                timeout=5,
                follow_redirects=False,
                transport=transport,
            ) as c,
        ):
            project = await _get(c, str(c.base_url).rstrip("/"))
            repo_id = project["id"]
            _target(project, repo, repo_id)
            task = ""
            if issue is not None:
                obj = await _get(c, f"issues/{issue}")
                task = _state(obj, issue)
                _require(
                    obj.get("pull_request") is None
                    and obj["html_url"] == f"{repo.base_url}/{repo.repo}/issues/{issue}"
                )
                if obj.get("repository") is not None:
                    _require(obj["repository"]["full_name"] == repo.repo)
            if pr is None:
                return Snapshot(repo_id, issue=task)
            state, head = await _pull(c, repo, repo_id, pr)
            try:
                checks = await _statuses(c, repo, repo_id, head)
            except _ERRORS:
                checks = "unknown"
            if (state, head) != await _pull(c, repo, repo_id, pr):
                raise Unavailable("moved")
            return Snapshot(repo_id, task, state, head, checks)
    except Unavailable:
        raise
    except (*_ERRORS, TimeoutError):
        raise Unavailable("connection") from None
