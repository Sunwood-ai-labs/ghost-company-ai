import asyncio
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
import pytest

from ghostco import usage
from ghostco.ledger import BudgetExceeded, Ledger, Scope
from ghostco.model import Model, ModelConfig, ModelError


@pytest.fixture
def job(tmp_path):
    db = Ledger(tmp_path / "independent.db")
    received = db.receive(Scope("site", "owner", "dm", "root"), "post", "project")
    return db, db.begin(received.job_id).job_id


def configure(home, **settings):
    (home / "data").mkdir(exist_ok=True)
    (home / "data/usage.json").write_text(json.dumps(settings), encoding="utf-8")


def response(value, content='{"summary":"secret-response"}'):
    return httpx.Response(
        200, json={"usage": value, "choices": [{"message": {"content": content}}]}
    )


def test_three_roles(job):
    db, key = job

    async def run():
        barrier = asyncio.Barrier(3)

        async def call(role, n):
            async def handle(request):
                await barrier.wait()
                return response({"prompt_tokens": n, "completion_tokens": n + 10})

            model = Model(
                ModelConfig("http://localhost", "m"), transport=httpx.MockTransport(handle)
            )
            with usage.record(db, key, role, "m"):
                if role == "research":
                    await model.read("secret-question", "secret-document")
                else:
                    await model.propose("secret-instructions", [])

        await asyncio.wait_for(
            asyncio.gather(call("research", 1), call("dev", 2), call("qa", 3)), timeout=5
        )

    asyncio.run(run())
    total, rows = db.call_history(key)
    assert total == 3
    assert {r["role"]: (r["input_tokens"], r["output_tokens"]) for r in rows} == {
        "research": (1, 11),
        "dev": (2, 12),
        "qa": (3, 13),
    }
    assert b"secret-" not in db.path.read_bytes()
    assert usage.report(db, key).count("成功1") == 3


def test_single_prices_and_missing(job, tmp_path, monkeypatch):
    db, key = job
    monkeypatch.setenv("TEST_API_KEY", "secret-key")
    configure(
        tmp_path, prices={"m": {"currency": "USD", "input_per_million": 2, "output_per_million": 5}}
    )
    responses = iter(
        [
            response({"prompt_tokens": 100, "completion_tokens": 20}),
            response({"prompt_tokens": True, "completion_tokens": -1}),
            response({"prompt_tokens": 7}, "secret-invalid"),
            response({"prompt_tokens": 10, "completion_tokens": 0}),
        ]
    )
    for i, name in enumerate(("m", "m", "m", "other")):
        model = Model(
            ModelConfig("https://example.org", name, "TEST_API_KEY"),
            transport=httpx.MockTransport(lambda request: next(responses)),
        )
        try:
            with usage.record(db, key, "single", name, home=tmp_path):
                asyncio.run(model.propose("secret-input", []))
        except ModelError:
            assert i == 2
    report = usage.report(db, key, home=tmp_path)
    assert "single 4回（成功3・取消0・失敗1・不明0）" in report
    assert "入力117 token（ほか1回不明）" in report
    assert "出力20 token（ほか2回不明）" in report
    assert "推定費用 0.0003 USD、3回分不明" in report
    assert "USD" not in usage.report(db, key)
    assert b"secret-" not in db.path.read_bytes()


def test_cancel_and_parent_exit(job):
    db, key = job
    with pytest.raises(asyncio.CancelledError), usage.record(db, key, "qa", "m"):
        raise asyncio.CancelledError
    script = """
import os, sys
from ghostco import usage
from ghostco.ledger import Ledger
with usage.record(Ledger(sys.argv[1]), sys.argv[2], "dev", "m"):
    os._exit(17)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(db.path), key], check=False, timeout=10
    )
    assert result.returncode == 17
    reopened = Ledger(db.path)
    reopened.recover()
    report = usage.report(reopened, key)
    assert "qa 1回（成功0・取消1" in report
    assert "dev 1回（成功0・取消0・失敗0・不明1）" in report
    assert report.count("入力不明 / 出力不明") == 2


@pytest.mark.parametrize("prior", [0, 23])
def test_last_slot_race(job, tmp_path, prior):
    db, key = job
    configure(tmp_path, limits={"dev": 1 if not prior else 24})
    for _ in range(prior):
        db.reserve_call(key)
    barrier = Barrier(4, timeout=5)

    def attempt(_):
        barrier.wait()
        try:
            with usage.record(db, key, "dev", "m", home=tmp_path):
                return True
        except BudgetExceeded:
            return False

    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(attempt, range(4))) == 1
    assert db.get(key).calls == prior + 1
    assert len(db.call_history(key)[1]) == 1
    if prior:
        assert "役割不明 23回" in usage.report(db, key)
    else:
        with usage.record(db, key, "qa", "m", home=tmp_path):
            pass
        assert db.get(key).calls == 2


@pytest.mark.parametrize("limit", [0, -1, 25, True, "2"])
def test_limits_fail_closed(job, tmp_path, limit):
    db, key = job
    configure(tmp_path, limits={"dev": limit})
    with pytest.raises(BudgetExceeded), usage.record(db, key, "dev", "m", home=tmp_path):
        pytest.fail("over budget")
    assert db.call_history(key) == (0, [])
