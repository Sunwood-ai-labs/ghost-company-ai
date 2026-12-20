import asyncio
import hashlib
from dataclasses import FrozenInstanceError, replace

import httpx
import pytest

from ghostco.drive import Drive, DriveError, Revision

SITE = "https://mm.example/team"
CHANNEL = "a" * 26
BOT = "b" * 26
URL = SITE + "/plugins/ai.sunwood.ghost-company/drive/" + CHANNEL
DATA = b"\xfb\xff\x00\x80"
ROW = {
    "id": "c" * 32,
    "channel": CHANNEL,
    "case": "案件",
    "name": "資料.bin",
    "author": BOT,
    "digest": hashlib.sha256(DATA).hexdigest(),
    "version": 2,
    "size": len(DATA),
    "created": 1234567890123,
}
REV = Revision(**ROW)


def exercise(handler, operation):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=True
        ) as client:
            return await operation(Drive(client, SITE, "secret", BOT))

    return asyncio.run(run())


def upload(d):
    return d.put(CHANNEL, REV.case, REV.name, 1, DATA)


def test_roundtrip():
    seen = []

    def handle(req):
        import json

        seen.append((req.method, str(req.url)))
        assert req.headers["authorization"] == "Bearer secret"
        assert req.headers["x-requested-with"] == "XMLHttpRequest"
        assert req.headers["x-ghost-drive"] == "1"
        assert max(req.extensions["timeout"].values()) <= 15
        if req.method == "POST":
            assert json.loads(req.content) == {
                "case": REV.case,
                "name": REV.name,
                "expected": 1,
                "content": "+/8AgA==",
            }
            return httpx.Response(201, json=ROW)
        if str(req.url) == URL:
            return httpx.Response(200, json=[ROW])
        return httpx.Response(200, content=DATA)

    async def run(d):
        assert await d.list(CHANNEL) == [REV]
        assert await upload(d) == REV

    exercise(handle, run)
    assert seen == [("GET", URL), ("POST", URL), ("GET", URL + "/" + REV.id)]
    with pytest.raises(FrozenInstanceError):
        REV.size = 0


@pytest.mark.parametrize(
    "changes",
    [
        {"channel": BOT},
        {"id": "../"},
        {"case": ".."},
        {"name": "a\\b"},
        {"author": "x"},
        {"version": True},
        {"size": 0},
        {"size": 8388609},
        {"created": -1},
        {"digest": "z" * 64},
    ],
)
def test_invalid_listing(changes):
    with pytest.raises(DriveError):
        exercise(lambda r: httpx.Response(200, json=[ROW | changes]), lambda d: d.list(CHANNEL))


@pytest.mark.parametrize(
    "changes",
    [
        {"author": CHANNEL},
        {"version": 3},
        {"case": "other"},
        {"name": "other"},
        {"digest": "0" * 64},
        {"size": 3},
    ],
)
def test_wrong_receipt(changes):
    with pytest.raises(DriveError):
        exercise(
            lambda r: (
                httpx.Response(200, json=ROW | changes)
                if r.method == "POST"
                else httpx.Response(200, content=DATA)
            ),
            upload,
        )


@pytest.mark.parametrize("payload", [b"bad!", DATA + b"x", DATA[:-1]])
def test_bad_readback(payload):
    with pytest.raises(DriveError):
        exercise(
            lambda r: (
                httpx.Response(200, json=ROW)
                if r.method == "POST"
                else httpx.Response(200, content=payload)
            ),
            upload,
        )


@pytest.mark.parametrize(
    "site",
    [
        "http://example.org",
        "https://a/",
        "https://user@a",
        "https://a?x",
        "https://a/#x",
        "https://a/../b",
        "http://localhost.evil",
    ],
)
def test_site(site):
    with pytest.raises(DriveError):
        Drive(None, site, "secret", BOT)


@pytest.mark.parametrize(
    "operation",
    [
        lambda d: d.list("../"),
        lambda d: d.read(replace(REV, id="/")),
        lambda d: d.put(CHANNEL, "a", "../x", 0, DATA),
        lambda d: d.put(CHANNEL, "a", "x", -1, DATA),
        lambda d: d.put(CHANNEL, "a", "x", 0, b""),
    ],
)
def test_invalid_input(operation):
    with pytest.raises(DriveError):
        exercise(lambda r: pytest.fail("unexpected request"), operation)


@pytest.mark.parametrize("status", [302, 403, 409, 500])
def test_http_failure(status):
    seen = []

    def handle(req):
        seen.append(str(req.url))
        return httpx.Response(status, headers={"location": "https://other.example"}, text="secret")

    with pytest.raises(DriveError) as exc:
        exercise(handle, lambda d: d.list(CHANNEL))
    assert "secret" not in str(exc.value)
    assert seen == [URL]


@pytest.mark.parametrize(
    "payload",
    [b"[]" + b" " * 512000, b"{}", b"secret", b"[null]", b"[" + b",".join([b"{}"] * 301) + b"]"],
)
def test_bad_body(payload):
    with pytest.raises(DriveError):
        exercise(lambda r: httpx.Response(200, content=payload), lambda d: d.list(CHANNEL))


@pytest.mark.parametrize("name", ["あ" * 86, "a∕b", "a\ufe0fb", "a\u2800b"])
def test_bad_label(name):
    with pytest.raises(DriveError):
        exercise(
            lambda r: httpx.Response(200, json=[ROW | {"name": name}]), lambda d: d.list(CHANNEL)
        )


def test_stream_limit():
    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield DATA
            yield b"!"
            pytest.fail("consumed past the limit")

    with pytest.raises(DriveError):
        exercise(lambda r: httpx.Response(200, stream=Body()), lambda d: d.read(REV))


def test_other_member():
    other = replace(REV, author=CHANNEL)

    async def check(d):
        assert await d.list(CHANNEL) == [other]
        assert await d.read(other) == DATA

    exercise(
        lambda r: (
            httpx.Response(200, json=[ROW | {"author": CHANNEL}])
            if str(r.url) == URL
            else httpx.Response(200, content=DATA)
        ),
        check,
    )


def test_transport_error():
    def fail(req):
        raise httpx.ReadTimeout("secret")

    with pytest.raises(DriveError) as exc:
        exercise(fail, lambda d: d.list(CHANNEL))
    assert "secret" not in str(exc.value)


def test_large_list():
    rows = [ROW | {"id": f"{i:032x}"} for i in range(301)]
    with pytest.raises(DriveError):
        exercise(lambda r: httpx.Response(200, json=rows), lambda d: d.list(CHANNEL))
