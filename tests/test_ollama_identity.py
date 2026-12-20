import asyncio

import httpx
import pytest

from ghostco import ollama_identity as identity

ENV = "GHOSTCO_OPENCODE_OLLAMA"
BASE = "http://127.0.0.1:11434"
NAME = "glm-4.7_flash:q4_K-M"
ROW = {"name": NAME, "digest": "ab" * 32, "size": 1}


def test_name():
    assert identity.valid(NAME)
    assert identity.valid("a" * 94 + ":1")
    for bad in (
        "a" * 95 + ":1",
        "glm",
        "glm:",
        ":tag",
        "a:b:c",
        "a:/",
        "a:..",
        ".a:b",
        "a..b:c",
        "a:Cloud9",
        "CLOUD:b",
        "a/b:c",
        "http://a:b",
        "a:b ",
        "a:b\n",
        "á:b",
        "a:４",
        "a:-tag",
    ):
        assert not identity.valid(bad)


def test_origin(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    with pytest.raises(ValueError):
        identity.origin()
    for good in (BASE, "http://127.0.0.2:1", "http://127.255.255.255:65535"):
        monkeypatch.setenv(ENV, good)
        assert identity.origin() == good
    for bad in (
        BASE + "/",
        BASE + "#",
        BASE + "?",
        BASE + "\n",
        " " + BASE,
        "https://127.0.0.1:1",
        "http://127.0.0.1",
        "http://localhost:1",
        "http://127.1:1",
        "http://127.0.0.256:1",
        "http://128.0.0.1:1",
        "http://u@127.0.0.1:1",
        "http://127.0.0.1:0",
        "http://127.0.0.1:65536",
    ):
        monkeypatch.setenv(ENV, bad)
        with pytest.raises(ValueError) as exc:
            identity.origin()
        assert bad not in str(exc.value)


@pytest.fixture
def mock_api(monkeypatch):
    monkeypatch.setenv(ENV, BASE)
    client = httpx.AsyncClient
    requests = []
    replies = []

    def handle(request):
        assert request.method == "GET"
        assert str(request.url) == BASE + "/api/tags"
        requests.append(request)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def factory(**options):
        assert options["trust_env"] is False
        assert options["follow_redirects"] is False
        assert 0 < options["timeout"] <= 5
        return client(transport=httpx.MockTransport(handle), **options)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    return requests, replies


def test_recheck(mock_api):
    requests, replies = mock_api
    for digest in (ROW["digest"], "0" * 64):
        replies.append(
            httpx.Response(
                200, json={"models": [dict(ROW, name="other:1"), dict(ROW, digest=digest)]}
            )
        )
        assert asyncio.run(identity.fingerprint(NAME)) == digest
    assert len(requests) == 2


def test_invalid_name_no_request(mock_api):
    with pytest.raises(ValueError):
        asyncio.run(identity.fingerprint("glm:cloud"))
    assert not mock_api[0]


@pytest.mark.parametrize(
    "models",
    [
        None,
        {},
        [],
        [None],
        [ROW, ROW],
        [dict(ROW, name=NAME.upper())],
        [dict(ROW, remote_host=None)],
        [dict(ROW, remote_model="")],
        [dict(ROW, digest="A" * 64)],
        [dict(ROW, digest="0" * 63)],
        [dict(ROW, digest=None)],
        [dict(ROW, size=True)],
        [dict(ROW, size=0)],
        [dict(ROW, size=-1)],
        [dict(ROW, size=1.5)],
    ],
)
def test_bad_model(mock_api, models):
    mock_api[1].append(httpx.Response(200, json={"models": models}))
    with pytest.raises(ValueError):
        asyncio.run(identity.fingerprint(NAME))


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(302, headers={"location": BASE + "/secret"}),
        httpx.Response(500, text="secret"),
        httpx.Response(200, text="secret"),
        httpx.Response(
            200, content=b" " * 1048577 + httpx.Response(200, json={"models": [ROW]}).content
        ),
        httpx.ReadTimeout(BASE + "/secret"),
    ],
)
def test_bad_response(mock_api, reply):
    mock_api[1].append(reply)
    with pytest.raises(ValueError) as exc:
        asyncio.run(identity.fingerprint(NAME))
    assert "secret" not in str(exc.value)
    assert BASE not in str(exc.value)
    assert len(mock_api[0]) == 1


def test_stops_reading_at_limit(mock_api):
    class Oversized(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b" " * 1048576
            yield b"x"
            pytest.fail("read beyond limit")

    mock_api[1].append(httpx.Response(200, stream=Oversized()))
    with pytest.raises(ValueError):
        asyncio.run(identity.fingerprint(NAME))
