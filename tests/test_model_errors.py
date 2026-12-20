import asyncio
from unittest.mock import patch

import httpx
import pytest

from ghostco.harnesses import External
from ghostco.model import Model, ModelConfig, ModelError

HOST = "private-provider.invalid"
KEY = "artificial-secret-key"
BODY = "private-response-body"
URL = f"https://{HOST}/v1"
DETAIL = f"{BODY} {KEY} {URL}"


def assert_safe_message(error, expected):
    message = str(error)
    for secret in (BODY, KEY, HOST):
        assert secret not in message
    assert expected in message


@pytest.mark.parametrize(
    ("status", "expected"),
    [(429, "利用制限"), (401, "認証"), (403, "認証"), (None, "応答時間")],
)
def test_direct_api_error(monkeypatch, status, expected):
    monkeypatch.setenv("TEST_API_KEY", KEY)
    requests = []

    def handle(request):
        requests.append(request)
        if status is None:
            raise httpx.ReadTimeout(DETAIL, request=request)
        return httpx.Response(status, json={"error": {"message": DETAIL}})

    config = ModelConfig(URL, "test", "TEST_API_KEY")
    model = Model(config, transport=httpx.MockTransport(handle))
    with pytest.raises(ModelError) as caught:
        asyncio.run(model.propose("test", []))
    assert len(requests) == 1
    assert requests[0].headers["Authorization"] == f"Bearer {KEY}"
    assert_safe_message(caught.value, expected)


def test_opencode_timeout():
    client = External("opencode/deepseek-v4.1-flash-free")
    with (
        patch("ghostco.opencode.complete", side_effect=TimeoutError(DETAIL)) as call,
        pytest.raises(ModelError) as caught,
    ):
        asyncio.run(client.propose("test", []))
    call.assert_called_once()
    call.assert_awaited_once()
    assert_safe_message(caught.value, "応答時間")
