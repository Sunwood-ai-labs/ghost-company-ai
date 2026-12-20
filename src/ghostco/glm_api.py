"""Standard GLM chat completions for Ghost Company."""

import asyncio
import json
import os
import re

import httpx

from .model import failure_reason

_ENDPOINTS = {
    "zai": ("https://api.z.ai/api/paas/v4/chat/completions", "ZAI_API_KEY"),
    "zhipu": ("https://open.bigmodel.cn/api/paas/v4/chat/completions", "ZHIPU_API_KEY"),
}
_MAX_BYTES = 2 * 1024 * 1024
_TIMEOUT = 90


class RequestFailed(ValueError):
    def __init__(self, reason: str):
        super().__init__("GLM request failed or response invalid")
        self.reason = reason


async def complete(
    provider: str, model: str, messages: list[dict[str, str]], *, transport=None
) -> dict:
    if not isinstance(provider, str) or provider not in _ENDPOINTS:
        raise ValueError("Invalid GLM provider")
    if not isinstance(model, str) or not re.fullmatch(r"glm-[a-z0-9]+(?:[.-][a-z0-9]+)*", model):
        raise ValueError("Invalid GLM model")
    if (
        not isinstance(messages, list)
        or not messages
        or not all(
            isinstance(item, dict)
            and item.keys() == {"role", "content"}
            and item["role"] in ("system", "user", "assistant")
            and isinstance(item["content"], str)
            for item in messages
        )
    ):
        raise ValueError("Invalid GLM messages")

    url, variable = _ENDPOINTS[provider]
    key = os.getenv(variable)
    if not key or not re.fullmatch(r"[!-~]+", key):
        raise ValueError("Missing or invalid GLM key")
    headers = {"Authorization": f"Bearer {key}", "Accept-Encoding": "identity"}
    data = {"model": model, "messages": messages, "response_format": {"type": "json_object"}}
    reason = "unavailable"
    try:
        async with (
            asyncio.timeout(_TIMEOUT),
            httpx.AsyncClient(
                transport=transport, trust_env=False, follow_redirects=False, timeout=_TIMEOUT
            ) as client,
            client.stream("POST", url, headers=headers, json=data) as response,
        ):
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise ValueError
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > _MAX_BYTES:
                    raise ValueError
                body.extend(chunk)
        payload = json.loads(body)
        if isinstance(payload, dict) and payload.get("model") == model:
            choices = payload.get("choices")
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                message = choices[0].get("message")
                if isinstance(message, dict) and isinstance(message.get("content"), str):
                    return payload
    except (httpx.HTTPError, OSError, ValueError, RecursionError) as exc:
        # Raise outside the handler so the original request/error is not chained.
        reason = failure_reason(exc)
    raise RequestFailed(reason)
