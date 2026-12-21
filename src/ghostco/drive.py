"""Bounded, authenticated client for the Mattermost team drive."""

import asyncio
import base64
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

import httpx

_MAX = 8 * 1024 * 1024
_INDEX = 500 * 1024


class DriveError(RuntimeError):
    """Safe to report without including URLs, credentials, or response bodies."""


@dataclass(frozen=True, slots=True)
class Revision:
    id: str
    channel: str
    case: str
    name: str
    author: str
    digest: str
    version: int
    size: int
    created: int


def _require(ok: object) -> None:
    if not ok:
        raise DriveError("Invalid drive data")


def _identifier(value: str) -> None:
    _require(isinstance(value, str) and re.fullmatch("[a-z0-9]{26}", value))


def _label(value: str) -> None:
    _require(isinstance(value, str) and value and value == value.strip())
    _require(len(value) <= 255 and not value.endswith("."))
    for char in value:
        _require(unicodedata.category(char)[0] in "LMNPS" or char in " 　")
        _require(char not in "/\\:∕⁄⧸／＼﹨∖⧵\u034f\u115f\u1160\u3164\uffa0\u2800")
        _require(not re.fullmatch(r"[\u180b-\u180f\ufe00-\ufe0f\U000e0100-\U000e01ef]", char))
    _require(len(value.encode("utf-8")) <= 255)


def validate_revision(item: Revision) -> Revision:
    _require(isinstance(item, Revision))
    _identifier(item.channel)
    _identifier(item.author)
    _label(item.case)
    _label(item.name)
    _require(isinstance(item.id, str) and re.fullmatch("[0-9a-f]{32}", item.id))
    _require(isinstance(item.digest, str) and re.fullmatch("[0-9a-f]{64}", item.digest))
    _require(type(item.version) is int and 1 <= item.version <= 300)
    _require(type(item.created) is int and 0 < item.created < 2**63)
    _require(type(item.size) is int and 1 <= item.size <= _MAX)
    return item


def _revision(row: object, channel: str) -> Revision:
    try:
        item = Revision(**row)
    except TypeError:
        raise DriveError("Invalid drive revision") from None
    _require(item.channel == channel)
    return validate_revision(item)


def _decode(body: bytes) -> object:
    try:
        return json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        raise DriveError("Invalid drive response") from None


def _site(site: str) -> None:
    _require(
        isinstance(site, str)
        and not site.endswith("/")
        and not re.search(r"[\s\\?#\x00-\x1f\x7f]", site)
    )
    try:
        url = urlsplit(site)
        _require(url.hostname and url.username is None and url.port != 0)
        _require(
            url.scheme == "https"
            or (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"})
        )
        _require(all(unquote(part) not in {".", ".."} for part in url.path.split("/")))
        _require(httpx.URL(site).host == url.hostname)
    except (ValueError, httpx.InvalidURL, UnicodeError):
        raise DriveError("Invalid drive site") from None


class Drive:
    def __init__(self, client: httpx.AsyncClient, site: str, token: str, bot: str):
        _site(site)
        _identifier(bot)
        _require(isinstance(token, str) and re.fullmatch("[!-~]+", token))
        self._client = client
        self._base = site + "/plugins/ai.sunwood.ghost-company/drive/"
        self._bot = bot
        self._headers = {
            "Authorization": "Bearer " + token,
            "X-Requested-With": "XMLHttpRequest",
            "X-Ghost-Drive": "1",
            "Accept-Encoding": "identity",
        }

    async def _request(self, path: str, limit: int, payload: dict | None = None) -> bytes:
        method = "GET" if payload is None else "POST"
        try:
            async with (
                asyncio.timeout(15),
                self._client.stream(
                    method,
                    self._base + path,
                    headers=self._headers,
                    json=payload,
                    auth=None,
                    follow_redirects=False,
                    timeout=15,
                ) as response,
            ):
                if not response.is_success:
                    raise DriveError(f"Drive request failed (HTTP {response.status_code})")
                _require(response.headers.get("content-encoding", "identity").lower() == "identity")
                declared = response.headers.get("content-length")
                if declared is not None:
                    _require(declared.isdecimal() and int(declared) <= limit)
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    _require(len(chunk) <= limit - len(body))
                    body.extend(chunk)
                _require(declared is None or len(body) == int(declared))
                return bytes(body)
        except (
            httpx.HTTPError,
            httpx.InvalidURL,
            httpx.StreamError,
            TimeoutError,
            OSError,
            ValueError,
        ):
            raise DriveError("Drive request failed") from None

    async def list(self, channel: str) -> list[Revision]:
        _identifier(channel)
        rows = _decode(await self._request(channel, _INDEX))
        _require(isinstance(rows, list) and len(rows) <= 300)
        items = [_revision(row, channel) for row in rows]
        _require(len({item.id for item in items}) == len(items))
        return items

    async def read(self, revision: Revision) -> bytes:
        validate_revision(revision)
        data = await self._request(revision.channel + "/" + revision.id, revision.size)
        _require(len(data) == revision.size and hashlib.sha256(data).hexdigest() == revision.digest)
        return data

    async def put(
        self, channel: str, folder: str, name: str, expected: int, data: bytes
    ) -> Revision:
        _identifier(channel)
        _label(folder)
        _label(name)
        _require(type(expected) is int and 0 <= expected < 300)
        _require(isinstance(data, bytes) and 1 <= len(data) <= _MAX)
        payload = {
            "case": folder,
            "name": name,
            "expected": expected,
            "content": base64.b64encode(data).decode("ascii"),
        }
        item = _revision(_decode(await self._request(channel, _INDEX, payload)), channel)
        _require(
            item.author == self._bot
            and item.case == folder
            and item.name == name
            and item.version == expected + 1
            and item.size == len(data)
            and item.digest == hashlib.sha256(data).hexdigest()
        )
        _require(await self.read(item) == data)
        return item
