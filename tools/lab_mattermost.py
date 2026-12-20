"""Disposable Linux Docker lab. Never accepts an existing Mattermost URL."""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import subprocess
import sys
import time
import traceback
from collections.abc import AsyncIterator, Iterator
from contextlib import ExitStack, asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from ghostco.mattermost import Mattermost, Post, format_message


def check(ok: object, reason: str) -> None:
    if not ok:
        raise RuntimeError(reason)


def docker(*args: str, timeout: int = 30) -> str:
    result = subprocess.run(
        ["docker", "--host", "unix:///var/run/docker.sock", *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        env={k: v for k, v in os.environ.items() if not k.startswith("DOCKER_")},
    )
    check(result.returncode == 0, f"docker {args[0]} failed")
    return result.stdout.strip()


def local_site(mapping: str) -> str:
    match = re.fullmatch(r"127\.0\.0\.1:([0-9]{1,5})", mapping)
    if not match or not 0 < int(match[1]) <= 65535:
        raise RuntimeError("unsafe Docker port mapping")
    return "http://" + mapping


@contextmanager
def containers() -> Iterator[str]:
    network = "ghostco-" + secrets.token_hex(8)
    password = secrets.token_hex(24)
    with ExitStack() as cleanup:
        docker("network", "create", network)
        cleanup.callback(docker, "network", "rm", network)

        def start(image: str, *options: str) -> str:
            cid = docker("create", "--network", network, *options, image, timeout=180)
            cleanup.callback(docker, "rm", "-fv", cid)
            docker("start", cid)
            return cid

        db = start(
            "postgres:16-alpine",
            "--network-alias",
            "db",
            "-e",
            "POSTGRES_PASSWORD=" + password,
            "--health-cmd",
            "pg_isready -h 127.0.0.1 -U postgres",
            "--health-interval",
            "1s",
            "--health-timeout",
            "2s",
            "--health-retries",
            "30",
        )

        deadline = time.monotonic() + 45
        for _ in range(40):
            state = docker("inspect", "--format", "{{.State.Health.Status}}", db, timeout=5)
            if state == "healthy":
                break
            check(state == "starting" and time.monotonic() < deadline, "database unavailable")
            time.sleep(1)
        else:
            raise RuntimeError("database startup timeout")
        mm = start(
            "mattermost/mattermost-team-edition:10.11.0",
            "-p",
            "127.0.0.1::8065",
            "-e",
            "MM_SQLSETTINGS_DRIVERNAME=postgres",
            "-e",
            f"MM_SQLSETTINGS_DATASOURCE=postgres://postgres:{password}@db:5432/postgres?sslmode=disable",
            "-e",
            "MM_SERVICESETTINGS_ENABLEBOTACCOUNTCREATION=true",
            "-e",
            "MM_SERVICESETTINGS_ENABLEUSERACCESSTOKENS=true",
            "-e",
            "MM_SERVICESETTINGS_ENABLEINCOMINGWEBHOOKS=true",
            "-e",
            "MM_SERVICESETTINGS_ENABLEDEVELOPER=false",
            "-e",
            "MM_TEAMSETTINGS_ENABLEOPENSERVER=true",
            "-e",
            "MM_EMAILSETTINGS_REQUIREEMAILVERIFICATION=false",
            "-e",
            "MM_EMAILSETTINGS_SENDEMAILNOTIFICATIONS=false",
            "-e",
            "MM_EMAILSETTINGS_ENABLEPREVIEWMODEBANNER=false",
            "-e",
            "MM_LOGSETTINGS_ENABLEDIAGNOSTICS=false",
            "-e",
            f"MM_PLUGINSETTINGS_ENABLE={str(bool(os.getenv('GHOSTCO_SCREEN_DIR') or os.getenv('GHOSTCO_LAB_DRIVE'))).lower()}",
            "-e",
            f"MM_PLUGINSETTINGS_ENABLEUPLOADS={str(bool(os.getenv('GHOSTCO_SCREEN_DIR') or os.getenv('GHOSTCO_LAB_DRIVE'))).lower()}",
            "-e",
            "MM_PLUGINSETTINGS_ENABLEMARKETPLACE=false",
            "-e",
            "MM_PLUGINSETTINGS_AUTOMATICPREPACKAGEDPLUGINS=false",
        )
        yield local_site(docker("port", mm, "8065/tcp"))


@dataclass(repr=False)
class Lab:
    site: str
    client: httpx.AsyncClient
    owner: str = ""
    admin: str = ""
    third: str = ""
    other: str = ""
    bot: str = ""
    token: str = ""
    dm: str = ""
    foreign: str = ""
    public: str = ""
    group: str = ""
    csrf: dict[str, str] = field(default_factory=dict, repr=False)

    def cli_env(self) -> dict[str, str]:
        return {
            "GHOSTCO_MM_URL": self.site,
            "GHOSTCO_MM_OWNER_ID": self.owner,
            "GHOSTCO_MM_BOT_TOKEN": self.token,
            "NO_PROXY": "127.0.0.1",
            "no_proxy": "127.0.0.1",
        }

    async def api(
        self, path: str, body=None, *, token: str | None = None, method: str | None = None
    ) -> dict:
        auth = self.admin if token is None else token
        response = await self.client.request(
            method or ("GET" if body is None else "POST"),
            "/api/v4" + path,
            headers={"Authorization": "Bearer " + auth} if auth else {},
            json=body,
        )
        check(response.is_success, f"API {path.split('/')[1]} failed ({response.status_code})")
        return response.json()

    async def user(self, name: str) -> tuple[str, str]:
        password = secrets.token_hex(20) + "aA3!"
        user = await self.api(
            "/users",
            {"email": name + "@example.com", "username": name, "password": password},
            token="",
        )
        login = await self.client.post(
            "/api/v4/users/login", json={"login_id": name, "password": password}
        )
        check(login.is_success and login.json()["id"] == user["id"], "login failed")
        # Only carry over the CSRF token from this disposable account's own login.
        csrf = login.cookies.get("MMCSRF")
        if csrf:
            self.csrf[user["id"]] = csrf
        self.client.cookies.clear()
        return user["id"], login.headers["Token"]

    async def configure_site(self) -> dict:
        # Docker chooses the host port only after the container starts.
        address = local_site(self.site.removeprefix("http://"))
        check(
            address == self.site == str(self.client.base_url).rstrip("/") and self.admin,
            "only configure the local disposable server",
        )
        await self.api("/config/patch", {"ServiceSettings": {"SiteURL": address}}, method="PUT")
        config = await self.api("/config")
        check(config["ServiceSettings"].get("SiteURL") == address, "unexpected SiteURL")
        return config["EmailSettings"]

    async def setup(self) -> None:
        async with asyncio.timeout(120):
            for _ in range(90):
                try:
                    ping = await self.client.get("/api/v4/system/ping")
                    if ping.is_success and ping.json().get("status") == "OK":
                        break
                except httpx.TransportError:
                    pass
                await asyncio.sleep(1)
            else:
                raise RuntimeError("Mattermost startup timeout")
        self.owner, self.admin = await self.user("ceo")
        check("system_admin" in (await self.api("/users/me"))["roles"].split(), "admin missing")
        email = await self.configure_site()
        check(email.get("SendEmailNotifications") is False, "lab mail must stay disabled")
        check(email.get("EnablePreviewModeBanner") is False, "email preview notice enabled")
        self.third, self.other = await self.user("observer")
        team = (
            await self.api(
                "/teams", {"name": "labteam", "display_name": "Ghost Company", "type": "O"}
            )
        )["id"]
        self.bot = (await self.api("/bots", {"username": "rin", "display_name": "リン"}))["user_id"]
        self.token = (await self.api(f"/users/{self.bot}/tokens", {"description": "lab only"}))[
            "token"
        ]
        for uid in (self.third, self.bot):
            await self.api(f"/teams/{team}/members", {"team_id": team, "user_id": uid})
        self.public = (
            await self.api(
                "/channels",
                {"team_id": team, "name": "labpublic", "display_name": "全体連絡", "type": "O"},
            )
        )["id"]
        await self.api(f"/channels/{self.public}/members", {"user_id": self.bot})
        self.dm = (await self.api("/channels/direct", [self.owner, self.bot]))["id"]
        self.foreign = (
            await self.api("/channels/direct", [self.third, self.bot], token=self.other)
        )["id"]
        self.group = (await self.api("/channels/group", [self.owner, self.third, self.bot]))["id"]

    async def post(
        self, text: str, root: str = "", channel: str = "", token: str | None = None
    ) -> dict:
        return await self.api(
            "/posts",
            {"channel_id": channel or self.dm, "message": text, "root_id": root},
            token=token,
        )

    async def posts(self, channel: str = "") -> list[dict]:
        result = await self.api(
            f"/channels/{channel or self.dm}/posts?per_page=100", token=self.token
        )
        return [result["posts"][key] for key in result["order"]]


async def install_webapp(instance: Lab) -> None:
    from ghostco.plugin import ID, bundle

    check(
        re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", instance.site)
        and str(instance.client.base_url).rstrip("/") == instance.site
        and instance.admin,
        "lab plugin destination",
    )
    server = os.getenv("GHOSTCO_LAB_DRIVE")
    package = bundle(server=Path(server) if server else None)
    response = await instance.client.post(
        "/api/v4/plugins",
        headers={"Authorization": "Bearer " + instance.admin},
        files={"plugin": ("ghost-company.tar.gz", package, "application/gzip")},
        timeout=25,
    )
    if not response.is_success:
        print("Lab plugin upload status", response.status_code, flush=True)
        raise RuntimeError("lab plugin upload failed")
    check(response.json()["id"] == ID, "lab plugin identity")
    await instance.api(f"/plugins/{ID}/enable", method="POST")
    apps = await instance.api("/plugins/webapp")
    check(any(p["id"] == ID for p in apps), "lab webapp unavailable")
    print("PASS Mattermost Web App plugin enabled on disposable server", flush=True)


@asynccontextmanager
async def lab() -> AsyncIterator[Lab]:
    with containers() as site:
        async with httpx.AsyncClient(base_url=site, trust_env=False, timeout=8) as client:
            instance = Lab(site, client)
            await instance.setup()
            if os.getenv("GHOSTCO_SCREEN_DIR") or os.getenv("GHOSTCO_LAB_DRIVE"):
                await install_webapp(instance)
            yield instance


class ObservedTransport(Mattermost):
    """Observe real frames before filtering, retaining the production decisions."""

    def __init__(self, instance: Lab):
        super().__init__(instance.site, instance.owner, instance.token)
        self.ready = asyncio.Event()
        self.frames: set[tuple[str, str]] = set()
        self.accepted: list[Post] = []

    async def _authenticate(self, socket) -> None:
        await super()._authenticate(socket)
        self.ready.set()

    async def _posted(self, event: dict) -> Post | None:
        if event.get("event") in ("posted", "post_edited"):
            raw = event["data"]["post"]
            post = json.loads(raw) if isinstance(raw, str) else raw
            self.frames.add((event["event"], post["id"]))
        return await super()._posted(event)

    async def receive(self, post: Post) -> None:
        self.accepted.append(post)

    async def wait_for(self, expected: set[tuple[str, str]]) -> None:
        async with asyncio.timeout(12):
            for _ in range(100):
                if expected <= self.frames:
                    return
                await asyncio.sleep(0.1)
        raise RuntimeError(f"missing {len(expected - self.frames)} WebSocket events")


async def reject_sources(mm, transport, seed, hook, request):
    """Deliver every rejected source and observe the corresponding WebSocket event."""
    foreign = await mm.post(request, channel=mm.foreign, token=mm.other)
    group = await mm.post(request, channel=mm.group)
    public = await mm.post(request, channel=mm.public)
    result = await mm.client.post("/hooks/" + hook["id"], json={"channel": "@rin", "text": request})
    check(result.is_success and result.text.strip() == "ok", "incoming hook failed")
    hooks = [
        p
        for p in await mm.posts()
        if p["message"] == request and p["props"].get("from_webhook") in ("true", True)
    ]
    check(len(hooks) == 1 and hooks[0]["user_id"] == mm.owner, "missing owner DM hook")
    edited = await mm.api("/posts/" + seed["id"] + "/patch", {"message": request}, method="PUT")
    check(edited["edit_at"] > 0 and edited["message"] == request, "edit failed")
    invalid = await mm.post(request, root=seed["id"])
    expected = {("posted", p["id"]) for p in (foreign, group, public, hooks[0], invalid)}
    expected.add(("post_edited", seed["id"]))
    await transport.wait_for(expected)
    return foreign, group, public


async def exercise(mm: Lab) -> None:
    seed = await mm.post("edit seed")
    hook = await mm.api(
        "/hooks/incoming", {"channel_id": mm.public, "display_name": "Lab", "channel_locked": False}
    )
    transport = ObservedTransport(mm)
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(transport.serve(transport.receive))
        try:
            await asyncio.wait_for(transport.ready.wait(), 20)
            root = (await mm.post("owner request"))["id"]
            await transport.wait_for({("posted", root)})
            request = "create lab file"
            foreign, group, public = await reject_sources(mm, transport, seed, hook, request)
            follow = (await mm.post("follow up", root=root))["id"]
            await transport.send(mm.dm, root, "lab reply")
            replies = [p for p in await mm.posts() if p["user_id"] == mm.bot and not p["type"]]
            check(
                len(replies) == 1
                and replies[0]["channel_id"] == mm.dm
                and replies[0]["root_id"] == root
                and replies[0]["message"] == format_message("lab reply"),
                "wrong reply",
            )
            await transport.wait_for({("posted", follow), ("posted", replies[0]["id"])})
            for channel, parent in (
                (mm.foreign, foreign["id"]),
                (mm.public, public["id"]),
                (mm.group, group["id"]),
                (mm.dm, foreign["id"]),
                (mm.dm, follow),
                (mm.dm, seed["id"]),
            ):
                try:
                    await transport.send(channel, parent, "forbidden")
                except RuntimeError as exc:
                    if "返信先" not in str(exc):
                        raise
                else:
                    raise RuntimeError("invalid destination accepted")
            for channel in (mm.foreign, mm.public, mm.group, mm.dm):
                actual = [
                    p["id"]
                    for p in await mm.posts(channel)
                    if p["user_id"] == mm.bot and not p["type"]
                ]
                check(
                    actual == ([replies[0]["id"]] if channel == mm.dm else []),
                    "unexpected bot post",
                )
            check(
                transport.accepted
                == [
                    Post(root, mm.dm, root, "owner request"),
                    Post(follow, mm.dm, root, "follow up"),
                ],
                "unexpected handler deliveries",
            )
        finally:
            await asyncio.wait_for(transport.close(), 15)


async def main() -> None:
    # websockets may consult system proxy settings even for loopback.
    os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1"
    async with lab() as mm:
        async with asyncio.timeout(120):
            await exercise(mm)
    print(
        "PASS Mattermost: owner DM + follow-up, 5 negative sources, edited root, "
        "thread reply, 6 rejected destinations, channel read-back, cleanup"
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:  # noqa: BLE001 - redact all credentials at the CLI boundary
        # HTTP exceptions can contain hook URLs, Docker errors can include credentials.
        def report(exc: Exception) -> None:
            if isinstance(exc, ExceptionGroup):
                for child in exc.exceptions:
                    report(child)
            else:
                trace = exc.__traceback__

                frames = [
                    f"{f.name}:{f.lineno}"
                    for f in traceback.extract_tb(trace)
                    if f.filename == __file__
                ]
                print("FAIL", type(exc).__name__, " ".join(frames), file=sys.stderr)

        report(error)
        sys.exit(1)
