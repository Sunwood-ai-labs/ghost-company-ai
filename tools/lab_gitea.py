"""Disposable Gitea project with two real commits and a file-based check."""

import asyncio
import base64
import json
import secrets
import socket
from contextlib import asynccontextmanager

import httpx

from tools.acceptance import require
from tools.lab_mattermost import docker, local_site
from tools.lab_office import until

IMAGE = (
    "docker.io/gitea/gitea@sha256:955056f78de5fca3ba2e9182343cbe989e834326dd4ff039afa38554f6cfa50e"
)
PROJECT = "workshop/hinata"
REPO = "repos/" + PROJECT
BRANCH = "review"
LIMIT = 24


@asynccontextmanager
async def local_gitea():
    """Keep the Gitea URL canonical, including the dynamically allocated host port."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        host = f"127.0.0.1:{listener.getsockname()[1]}"
    site = local_site(host)
    flags = {
        "server__ROOT_URL": site + "/",
        "server__DOMAIN": "127.0.0.1",
        "server__DISABLE_SSH": "true",
        "server__OFFLINE_MODE": "true",
        "security__INSTALL_LOCK": "true",
        "service__REQUIRE_SIGNIN_VIEW": "true",
        "service__DISABLE_REGISTRATION": "true",
        "actions__ENABLED": "false",
        "repository__FORCE_PRIVATE": "true",
        "database__DB_TYPE": "sqlite3",
    }
    cid = docker(
        "create",
        "--publish",
        host + ":3000",
        "--cap-drop=ALL",
        "--security-opt",
        "no-new-privileges",
        *(arg for k, v in flags.items() for arg in ("-e", f"GITEA__{k}={v}")),
        IMAGE,
        timeout=100,
    )
    try:
        docker("start", cid)
        require(local_site(docker("port", cid, "3000/tcp")) == site)
        password = "Tmp!" + secrets.token_hex(18)
        async with httpx.AsyncClient(
            base_url=site + "/api/v1/", trust_env=False, timeout=6
        ) as client:

            async def ready():
                try:
                    # The private instance rejects anonymous requests to /api/v1/version.
                    response = await client.get(site + "/api/healthz")
                    return response.status_code == 200 and response.json().get("status") == "pass"
                except httpx.TransportError:
                    return False

            await until(ready, 24)
            docker(
                "exec",
                cid,
                "gitea",
                "admin",
                "user",
                "create",
                "--username",
                "workshop",
                "--email",
                "workshop@example.invalid",
                "--password",
                password,
                "--must-change-password=false",
                timeout=16,
            )
            client.auth = ("workshop", password)
            identity = (await client.get("user")).raise_for_status().json()
            require(identity["login"] == "workshop")
            repo = (
                (
                    await client.post(
                        "user/repos",
                        json={
                            "name": "hinata",
                            "auto_init": True,
                            "default_branch": "main",
                            "private": True,
                        },
                    )
                )
                .raise_for_status()
                .json()
            )
            require(repo["full_name"] == PROJECT and repo["private"] is True)
            token = (
                (
                    await client.post(
                        "users/workshop/tokens",
                        json={"name": "reader", "scopes": ["read:repository", "read:issue"]},
                    )
                )
                .raise_for_status()
                .json()["sha1"]
            )
            require(bool(token))
            yield site, client, token
    finally:
        docker("rm", "-fv", cid)


def _file(n):
    raw = json.dumps({"lamps_required": LIMIT, "lamps_checked": n}, indent=2).encode()
    return base64.b64encode(raw).decode("ascii")


async def create(client):
    issue = (
        (await client.post(REPO + "/issues", json={"title": "Check the lamps before opening"}))
        .raise_for_status()
        .json()
    )
    require(issue["number"] == 1)
    (
        await client.post(
            REPO + "/contents/check.json",
            json={
                "branch": "main",
                "new_branch": BRANCH,
                "content": _file(20),
                "message": "Record first inspection",
            },
        )
    ).raise_for_status()
    pr = (
        (
            await client.post(
                REPO + "/pulls",
                json={
                    "base": "main",
                    "head": BRANCH,
                    "title": "Record how many lamps passed inspection",
                },
            )
        )
        .raise_for_status()
        .json()
    )
    require(pr["number"] == 2 and pr["head"]["ref"] == BRANCH)
    sha = pr["head"]["sha"]
    await check(client, sha, "failure")
    return sha


async def change(client, old):
    path = REPO + "/contents/check.json"
    source = (await client.get(path, params={"ref": old})).raise_for_status().json()
    update = (
        (
            await client.put(
                path,
                json={
                    "branch": BRANCH,
                    "sha": source["sha"],
                    "content": _file(LIMIT),
                    "message": "Inspect the remaining four lamps",
                },
            )
        )
        .raise_for_status()
        .json()
    )
    sha = update["commit"]["sha"]
    require(old != sha)

    async def current():
        pr = (await client.get(REPO + "/pulls/2")).raise_for_status().json()
        return pr["head"]["sha"] == sha

    await until(current, 8)
    return sha


async def check(client, sha, expected):
    data = (
        (await client.get(REPO + "/contents/check.json", params={"ref": sha}))
        .raise_for_status()
        .json()
    )
    fields = json.loads(base64.b64decode(data["content"]))
    result = (
        "success" if fields["lamps_checked"] == fields["lamps_required"] == LIMIT else "failure"
    )
    require(result == expected)
    status = (
        (
            await client.post(
                REPO + "/statuses/" + sha, json={"state": result, "context": "hinata/light-count"}
            )
        )
        .raise_for_status()
        .json()
    )
    require(status["status"] == result)


async def probe():
    async with asyncio.timeout(150), local_gitea() as (_, client, _token):
        first = await create(client)
        latest = await change(client, first)
        await check(client, latest, "success")
    print("PASS Gitea: issue, PR and two different heads with measured statuses")


if __name__ == "__main__":
    asyncio.run(probe())
