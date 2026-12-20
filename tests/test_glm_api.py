import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from ghostco import glm_api

MODEL = "glm-4.7-flash"
MESSAGES = [{"role": "user", "content": "private-input"}]
PAYLOAD = {
    "model": MODEL,
    "usage": {"total_tokens": 17},
    "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
}


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    values = {"ZAI_API_KEY": "fake-secret", "ZHIPU_API_KEY": "other-secret"}
    monkeypatch.setattr(glm_api, "os", SimpleNamespace(getenv=values.get))
    return values


def run(handler, provider="zai", model=MODEL, messages=MESSAGES):
    return asyncio.run(
        glm_api.complete(provider, model, messages, transport=httpx.MockTransport(handler))
    )


@pytest.mark.parametrize(
    "provider,host,key",
    [("zai", "api.z.ai", "fake-secret"), ("zhipu", "open.bigmodel.cn", "other-secret")],
)
def test_request(provider, host, key):
    def handler(request):
        assert request.method == "POST"
        assert str(request.url) == f"https://{host}/api/paas/v4/chat/completions"
        assert request.headers["authorization"] == f"Bearer {key}"
        assert set(request.extensions["timeout"].values()) == {90}
        assert json.loads(request.content) == {
            "model": MODEL,
            "messages": MESSAGES,
            "response_format": {"type": "json_object"},
        }
        return httpx.Response(200, json=PAYLOAD)

    assert run(handler, provider) == PAYLOAD


@pytest.mark.parametrize("key", [None, "", " ", "fake-secret\ninjection"])
def test_invalid_key(keys, key):
    keys["ZAI_API_KEY"] = key
    with pytest.raises(ValueError, match="^Missing or invalid GLM key$"):
        run(lambda request: pytest.fail("unexpected request"))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"provider": "coding"},
        {"provider": "https://example.invalid"},
        {"model": "GLM-4"},
        {"model": "glm-"},
        {"model": "glm-4\n"},
        {"model": "glm-../private-input"},
        {"model": "glm-4?x"},
        {"messages": []},
        {"messages": [{"role": "unknown", "content": "private-input"}]},
        {"messages": [{"role": "user", "content": 1}]},
    ],
)
def test_invalid_input(kwargs):
    with pytest.raises(ValueError, match=r"^Invalid GLM (provider|model|messages)$"):
        run(lambda request: pytest.fail("unexpected request"), **kwargs)


@pytest.mark.parametrize(
    "result",
    [
        httpx.Response(307, headers={"Location": "https://example.invalid"}),
        httpx.Response(401, text="fake-secret"),
        httpx.Response(503, text="private-input"),
        httpx.ReadTimeout("fake-secret"),
        httpx.ConnectError("private-input"),
        httpx.Response(200, content=b"external-body"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"model": MODEL, "choices": []}),
        httpx.Response(200, json={**PAYLOAD, "model": "glm-4"}),
        httpx.Response(200, json={**PAYLOAD, "model": None}),
    ],
)
def test_error_is_private_and_not_retried(result):
    calls = []

    def handler(request):
        calls.append(request.url)
        if isinstance(result, Exception):
            raise result
        return result

    with pytest.raises(ValueError, match="^GLM request failed or response invalid$") as error:
        run(handler)
    assert error.value.__context__ is None
    assert len(calls) == 1


def test_stream_limit(monkeypatch):
    body = json.dumps(PAYLOAD).encode()
    monkeypatch.setattr(glm_api, "_MAX_BYTES", len(body))

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield body
            yield b" "
            pytest.fail("read past limit")

    assert run(lambda request: httpx.Response(200, content=body)) == PAYLOAD
    with pytest.raises(ValueError):
        run(lambda request: httpx.Response(200, stream=Stream()))


def test_deadline(monkeypatch):
    monkeypatch.setattr(glm_api, "_TIMEOUT", 0.01)

    async def slow(request):
        await asyncio.sleep(0.2)
        return httpx.Response(200, json=PAYLOAD)

    with pytest.raises(ValueError):
        run(slow)


def test_cancellation():
    async def scenario():
        started = asyncio.Event()

        async def slow(request):
            started.set()
            await asyncio.sleep(1)
            return httpx.Response(200, json=PAYLOAD)

        task = asyncio.create_task(
            glm_api.complete("zai", MODEL, MESSAGES, transport=httpx.MockTransport(slow))
        )
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
