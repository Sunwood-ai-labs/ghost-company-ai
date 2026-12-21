import json

import pytest

from tools.lab_native_acp_local import verify_request, verify_stream

TAG = "willow:4b"
VALUE = "MAPLE-123456af"


def stream(model=TAG, value=VALUE, tools=None, finish="stop", usage=32):
    frames = [
        {
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "delta": {"content": json.dumps({"answer": value}), "tool_calls": tools},
                    "finish_reason": finish,
                }
            ],
            "usage": {"prompt_tokens": usage, "completion_tokens": 3},
        }
    ]
    return (
        "".join("data: " + json.dumps(row) + "\n\n" for row in frames) + "data: [DONE]\n\n"
    ).encode()


def test_check_local_exchange():
    request = {
        "stream": True,
        "model": TAG,
        "messages": [
            {
                "role": "user",
                "content": 'Reply with just this JSON object: {"answer":"MAPLE-123456af"}',
            }
        ],
    }
    assert verify_request(request, TAG) == VALUE
    assert verify_stream(stream(), TAG, VALUE) == {
        "model": TAG,
        "input": 32,
        "output": 3,
        "tools": 0,
    }
    for key, value in (
        ("tools", [{}]),
        ("stream", False),
        ("model", "other"),
        ("functions", [{}]),
        ("messages", [{"role": "user", "content": "wrong"}]),
    ):
        with pytest.raises(ValueError):
            verify_request({**request, key: value}, TAG)


def test_refuse_incomplete_or_wrong_answer():
    for s in (
        stream()[:-15],
        stream(model="other"),
        stream(usage=0),
        stream(usage=True),
        stream(finish="limit"),
        stream(value="wrong"),
        stream(tools=[{}]),
    ):
        with pytest.raises(ValueError):
            verify_stream(s, TAG, VALUE)
